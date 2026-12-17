"""Only reviewed excerpts may leave this trial. A preference never grants permission."""
TEAM='对照两份公开材料核实差异，默认由执行成员独立核对一次，主导复核。'
SOLO='对照两份公开材料核实差异，默认由主导独自完成，不调用执行成员。'

def assignment(view):
    group,=[g for g in view['groups'] if g['id']=='assign']
    return group['text'].splitlines()[0]
