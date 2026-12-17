import { randomUUID, createHmac, timingSafeEqual, createHash } from 'node:crypto'
import { appendFileSync, readFileSync } from 'node:fs'
import { dirname } from 'node:path'

const EXPECTED_MODEL = 'workbuddy/deepseek-v4.1-flash'
const TOOLS = new Map([
  ['beaver_team_guide', 'team_guide'],
  ['beaver_team_steps', 'team_steps'],
])
const SOURCE_LINE_RE = /(?:^|\r?\n)(?:[0-9]{2}[ \t]+\S|公开说明：|宣传稿：)/

const canon = v =>
  Array.isArray(v)
    ? JSON.stringify(v.map(canon))
    : v && typeof v === 'object'
      ? JSON.stringify(
          Object.keys(v)
            .sort()
            .map(k => [k, canon(v[k])])
        )
      : JSON.stringify(v)

const isPlainObject = v => Boolean(v && typeof v === 'object' && !Array.isArray(v))
const hasSourceLine = s => typeof s === 'string' && SOURCE_LINE_RE.test(s)

const usedNonces = new Set()

export const OfflineFlowPlugin = async ({ client, directory }) => {
  const root = process.env.BEAVER_ROOT || dirname(process.env.HOME)
  const log = entry => appendFileSync(root + '/oc.jsonl', JSON.stringify({ at: Date.now(), directory: directory ?? null, ...entry }) + '\n')

  const spec = JSON.parse(readFileSync(root+'/binding.json','utf8'))
  const port = spec.port
  const config = () => readFileSync(root+'/user/.config/opencode/opencode.json')
  const initialHash=createHash('sha256').update(config()).digest('hex')
  const verify = async () => {
    const hash=createHash('sha256').update(readFileSync(root+'/user/.config/opencode/opencode.json')).digest('hex')
    if (hash!==initialHash) throw Error('运行中设置已变，工坊已暂停。请重开原聊天核对新设置。')
    if (hash!==spec.config) {
      if(!spec.pinned) throw Error('配置已变，工坊暂停。')
      const original=spec.snapshot
      if(createHash('sha256').update(original).digest('hex')!==spec.config) throw Error('工坊首配原件已变。')
    }
    for(let i=0;i<30;i++) {
      const challenge=randomUUID()
      let res
      try {
        res=await fetch('http://127.0.0.1:'+port+'/health/'+challenge,{redirect:'error',signal:AbortSignal.timeout(400)})
      } catch {
        await new Promise(resolve=>setTimeout(resolve,100))
        continue
      }
      if(res.status===409) throw Error('运行中设置已变，工坊已暂停。请重开原聊天核对新设置。')
      const proof=Buffer.from((await res.text()).trim(),'hex')
      const expected=createHmac('sha256',Buffer.from(spec.verify,'hex')).update(challenge+':'+hash).digest()
      if(!res.ok || proof.length!==expected.length || !timingSafeEqual(proof,expected)) throw Error('wrong-local-service')
      return
    }
    if(spec.pinned && JSON.stringify(JSON.parse(spec.snapshot).permission)!==JSON.stringify(JSON.parse(config()).permission))
      throw Error('工具权限有变化，工坊没有启动。请核对权限和其他设置后重开原聊天。')
    throw Error('工坊未启动，未执行协作。请核对工具、插件和本机服务后重开原聊天。')
  }
  const post = async (url, payload) => {
    await verify()
    const res = await fetch(`http://127.0.0.1:${port}${url}`, {
      method: 'POST', redirect: 'error',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    const text = await res.text()
    if (!res.ok) {
      throw Error(`http-${url}-${res.status}:${text}`)
    }
    return text
  }

  const only = (xs, label) => {
    if (!Array.isArray(xs) || xs.length !== 1) {
      throw Error(`${label}:${Array.isArray(xs) ? xs.length : 'non-array'}`)
    }
    return xs[0]
  }

  const instance = randomUUID()
  let sysSeq = 0
  const submitted = new Map()
  const pendingBuildSys = new Map()
  const pendingTitleSys = new Map()
  const before = new Map()

  const asks = new Map()
  const replies = new Map()
  const approvals = new Map()
  const confirm = async (sid,cid,mid,tool,id,reply) => {
    const raw=JSON.stringify([instance,sid,cid,mid,tool,id,reply])
    const mac=createHmac('sha256',Buffer.from(spec.verify,'hex')).update(raw).digest('hex')
    return post('/permission',{raw,mac})
  }
  return {
    event: async ({event}) => {
      const e=event.properties
      if(event.type==='permission.asked' && TOOLS.has(e.permission) && e.tool?.callID) {
        approvals.delete(JSON.stringify([e.sessionID,e.permission]))
        asks.set(e.id,e)
        log({kind:'permission',event})
      }
      if(event.type!=='permission.replied' || !asks.has(e.requestID))return
      const a=asks.get(e.requestID)
      asks.delete(e.requestID)
      if(e.sessionID!==a.sessionID)return
      log({kind:'permission',event})
      if(!['once','always','reject'].includes(e.reply))return
      if(e.reply==='always' && (JSON.stringify(a.patterns)!=='["*"]' || JSON.stringify(a.always)!=='["*"]'))return
      const result=confirm(e.sessionID,a.tool.callID,a.tool.messageID,a.permission,a.id,e.reply).catch(()=> 'stopped')
      replies.set(a.tool.callID,{result,id:a.id})
    },
    'chat.message': async (i, o) => {
      log({
        kind: 'chat.message',
        sessionID: i?.sessionID ?? null,
        messageID: o?.message?.id ?? null,
        role: o?.message?.role ?? null,
        agent: o?.message?.agent ?? i?.agent ?? null,
        model: o?.message?.model ?? i?.model ?? null,
        parts: (o?.parts || []).map(p => ({
          type: p?.type ?? null,
          synthetic: Boolean(p?.synthetic),
          ignored: Boolean(p?.ignored),
          text: typeof p?.text === 'string' ? p.text : null,
        })),
      })
      if (o?.message?.id) {
        submitted.set(o.message.id, structuredClone(o))
      }
    },

    'experimental.chat.system.transform': async (i, o) => {
      const sid = i?.sessionID
      const model = i?.model ? `${i.model.providerID}/${i.model.id}` : null
      if (typeof sid !== 'string' || !sid) {
        log({ kind: 'system.transform.ignored', model })
        return
      }
      const validArr = Array.isArray(o?.system) && o.system.every(s => typeof s === 'string')
      const sysArr = validArr ? [...o.system] : null
      const isTitle = Boolean(sysArr && sysArr.length > 0 && sysArr[0].startsWith('You are a title generator.'))
      const seq = ++sysSeq
      const table = isTitle ? pendingTitleSys : pendingBuildSys
      const prev = table.get(sid)
      if (!validArr || (prev && (prev.ambiguous || prev.rec !== null))) {
        table.set(sid, { ambiguous: true, rec: null })
        log({ kind: 'system.transform.ambiguous', sysSeq: seq, sid, model, isTitle })
        return
      }
      const rec = { sysSeq: seq, sid, model, isTitle, system: sysArr }
      table.set(sid, { ambiguous: false, rec })
      log({ kind: 'system.transform', sysSeq: seq, sid, model, isTitle, system: sysArr })
    },

    'chat.headers': async (i, o) => {
      const sid = i?.sessionID
      const agent = i?.agent
      const turn = i?.message?.id
      const userRole = i?.message?.role
      const msgSid = i?.message?.sessionID
      const model = i?.model ? `${i.model.providerID}/${i.model.id}` : ''
      const userModel = i?.message?.model ? `${i.message.model.providerID}/${i.message.model.modelID}` : model
      const sub = typeof turn === 'string' ? submitted.get(turn) : null

      if (
        typeof sid !== 'string' ||
        !sid ||
        typeof agent !== 'string' ||
        !agent ||
        typeof turn !== 'string' ||
        !turn ||
        userRole !== 'user' ||
        (msgSid && msgSid !== sid) ||
        !sub ||
        sub.message?.sessionID !== sid ||
        sub.message?.role !== 'user' ||
        model !== EXPECTED_MODEL ||
        userModel !== EXPECTED_MODEL
      ) {
        log({ kind: 'chat.headers.rejected', sid, agent, turn, userRole, model, userModel, hasSubmitted: Boolean(sub) })
        throw Error('invalid-native-header-context')
      }

      let system = []
      let matchedSeq = null
      if (agent === 'title') {
        const slot = pendingTitleSys.get(sid) || null
        pendingTitleSys.delete(sid)
        if (slot?.ambiguous) {
          log({ kind: 'chat.headers.rejected', reason: 'ambiguous-title-system', sid, turn, agent })
          throw Error('ambiguous-title-system')
        }
        if (slot?.rec) {
          if (slot.rec.sid !== sid || slot.rec.model !== EXPECTED_MODEL || !slot.rec.isTitle) {
            log({ kind: 'chat.headers.rejected', reason: 'title-system-mismatch', sid, turn, agent })
            throw Error('title-system-mismatch')
          }
          system = slot.rec.system
          matchedSeq = slot.rec.sysSeq
        }
      } else {
        const slot = pendingBuildSys.get(sid) || null
        pendingBuildSys.delete(sid)
        if (!slot || slot.ambiguous || !slot.rec) {
          log({ kind: 'chat.headers.rejected', reason: 'missing-or-ambiguous-main-system', sid, turn, agent })
          throw Error('missing-or-ambiguous-main-system')
        }
        if (
          slot.rec.sid !== sid ||
          slot.rec.model !== EXPECTED_MODEL ||
          slot.rec.isTitle ||
          !Array.isArray(slot.rec.system) ||
          slot.rec.system.length === 0 ||
          !slot.rec.system.every(s => typeof s === 'string')
        ) {
          log({ kind: 'chat.headers.rejected', reason: 'main-system-mismatch', sid, turn, agent })
          throw Error('main-system-mismatch')
        }
        system = slot.rec.system
        matchedSeq = slot.rec.sysSeq
      }

      await verify()
      const flowMeta = {
        req: randomUUID(),
        instance,
        hostPid: process.pid,
        sid,
        turn,
        agent,
        model: EXPECTED_MODEL,
        system,
      }
      if (!o || !o.headers || typeof o.headers !== 'object') {
        throw Error('missing-headers-object')
      }
      o.headers['x-flow-meta'] = Buffer.from(JSON.stringify(flowMeta), 'utf8').toString('base64')
      log({ kind: 'chat.headers', sysSeq: matchedSeq, ...flowMeta })
    },

    'tool.execute.before': async (i, o) => {
      if (!TOOLS.has(i?.tool)) return
      const key = JSON.stringify([i?.sessionID, i?.callID])
      log({ kind: 'pre', i, o })
      if (!i?.sessionID || !i?.callID || !isPlainObject(o?.args) || before.has(key)) {
        before.set(key, { ambiguous: true, args: null })
        return
      }
      before.set(key, { ambiguous: false, args: structuredClone(o.args) })
    },

    'tool.execute.after': async (i, o) => {
      const name = TOOLS.get(i?.tool)
      if (!name) return
      const sid = i?.sessionID
      const cid = i?.callID
      const key = JSON.stringify([sid, cid])
      log({ kind: 'post', i, o })
      try {
        if (!sid || !cid || !before.has(key)) {
          throw Error('missing-before')
        }
        const preEntry = before.get(key)
        before.delete(key)
        if (preEntry.ambiguous || !isPlainObject(preEntry.args)) {
          throw Error('ambiguous-or-invalid-before-args')
        }
        const args = preEntry.args

        const contentItem = only(o?.content, 'result')
        if (contentItem?.type !== 'text' || typeof contentItem?.text !== 'string') {
          throw Error('invalid-stub-content')
        }
        const nonce = contentItem.text.trim()
        if (!/^stub-[0-9a-f]{32}$/.test(nonce)) {
          throw Error(`invalid-nonce:${nonce.slice(0, 64)}`)
        }
        if (usedNonces.has(nonce)) {
          throw Error('replayed-nonce')
        }
        usedNonces.add(nonce)

        const res = await client.session.messages({ path: { id: sid } })
        const ms = Array.isArray(res) ? res : res?.data
        if (!Array.isArray(ms)) {
          throw Error('invalid-session-messages')
        }

        const a = only(
          ms.filter(
            m =>
              m?.info?.sessionID === sid &&
              m?.info?.role === 'assistant' &&
              Array.isArray(m?.parts) &&
              m.parts.some(p => p?.type === 'tool' && p?.callID === cid && p?.tool === i.tool)
          ),
          'assistant'
        )
        const tp = only(
          a.parts.filter(p => p?.type === 'tool' && p?.callID === cid && p?.tool === i.tool),
          'toolPart'
        )
        log({
          kind: 'messages',
          sid,
          cid,
          count: ms.length,
          assistantID: a?.info?.id ?? null,
          parentID: a?.info?.parentID ?? null,
          assistantCompleted: a?.info?.time?.completed ?? null,
          toolStatus: tp?.state?.status ?? null,
        })
        if (tp?.state?.status !== 'running' || Boolean(a?.info?.time?.completed)) {
          throw Error('call-not-running')
        }

        const users = ms.filter(m => m?.info?.role === 'user' && m?.info?.sessionID === sid)
        const u = only(
          users.filter(m => m.info.id === a.info.parentID),
          'user'
        )
        if (users[users.length - 1]?.info?.id !== u.info.id) {
          throw Error('not-latest-turn')
        }

        const msg = submitted.get(u.info.id)
        const text = m =>
          only(
            (m?.parts || []).filter(p => p?.type === 'text' && !p?.synthetic && !p?.ignored),
            'text'
          ).text

        let src = null
        let srcText = null
        for (let idx = users.length - 1; idx >= 0; idx--) {
          const candidate = users[idx]
          const candidateText = text(candidate)
          if (hasSourceLine(candidateText)) {
            src = candidate
            srcText = candidateText
            break
          }
        }
        if (!src || srcText === null) {
          throw Error('missing-source')
        }

        const model = `${a.info.providerID}/${a.info.modelID}`
        const uModel = `${u.info.model?.providerID}/${u.info.model?.modelID}`

        if (
          !msg ||
          msg.message?.sessionID !== sid ||
          text(msg) !== text(u) ||
          model !== EXPECTED_MODEL ||
          uModel !== model ||
          a.info.agent !== 'build' ||
          u.info.agent !== 'build' ||
          canon(args) !== canon(i.args) ||
          canon(args) !== canon(tp.state?.input)
        ) {
          throw Error('mismatch')
        }

        const scopeKey=JSON.stringify([sid,i.tool])
        let save
        if(JSON.parse(config()).permission[i.tool]==='ask'){
          for(let k=0;k<60 && !replies.has(cid) && !approvals.has(scopeKey);k++)await new Promise(resolve=>setTimeout(resolve,10))
          const fresh=replies.get(cid)
          replies.delete(cid)
          if(fresh){
            const confirmed=await fresh.result
            if(!['once','always'].includes(confirmed))throw Error('missing-approval')
            if(confirmed==='always')save=fresh.id
          }else{
            const prior=approvals.get(scopeKey)
            if(!prior || await confirm(sid,cid,a.info.id,i.tool,prior,'reuse')!=='reuse')throw Error('missing-current-approval')
          }
        }
        const outText = await post('/native', {
          name,
          sid,
          cid,
          turn: u.info.id,
          source: src.info.id,
          model,
          original: srcText,
          text: text(u),
          args,
          nonce,
        })
        if(save && outText!=='确认失效')approvals.set(scopeKey,save)
        o.content = [{ type: 'text', text: outText }]
        log({ kind: 'native_ok', sid, cid, turn: u.info.id, source: src.info.id, name, nonce })
      } catch (e) {
        const reason = String(e?.message || e)
        log({ kind: 'fault', sid, cid, name, reason })
        let faultText = '本次操作已停止，请核对当前权限和原单状态。'
        try {
          faultText = await post('/fault', { reason })
        } catch (fe) {
          log({ kind: 'fault_post_error', sid, cid, error: String(fe?.message || fe) })
        }
        o.content = [{ type: 'text', text: faultText }]
      }
    },
  }
}
