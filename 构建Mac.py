import os,subprocess,shutil,plistlib
from pathlib import Path as P
app=P('构建/Mac/河狸工坊.app')
c=app/'Contents'; r=c/'Resources'; binary=c/'MacOS'/'BeaverWorkshop'
binary.parent.mkdir(exist_ok=True,parents=True);r.mkdir(exist_ok=True,parents=True)
src=P('源码')
old=P(os.environ['BEAVER_DEPS']).resolve()
if not (r/'runtime').exists():shutil.copytree(old/'runtime',r/'runtime',symlinks=True)
shutil.copytree(src/'core',r/'core',dirs_exist_ok=True,ignore=shutil.ignore_patterns('*.pyc','__pycache__'))
for icon in (src/'assets').glob('*'):
 if icon.suffix!='.ico':shutil.copy2(icon,r)
shutil.copy2(src/'panel.html',r)
shutil.copy2(src/'bot-quick.html',r)
kit=P('原窗套件')
target=r/'原窗套件'
shutil.copytree(kit,target,dirs_exist_ok=True,ignore=shutil.ignore_patterns('*.pyc','__pycache__','.DS_Store'))
shutil.copytree(src/'core',target/'源码/core',dirs_exist_ok=True,ignore=shutil.ignore_patterns('*.pyc','__pycache__'))
shutil.copytree(old/'原窗套件/宿主',target/'宿主',dirs_exist_ok=True)
(target/'构建').mkdir(exist_ok=True)
subprocess.run(['swiftc','-disallow-use-new-driver','-swift-version','5','-parse-as-library','-target','arm64-apple-macosx14.0','-module-cache-path','构建/模块',src/'mac/ScopePicker.swift',src/'mac/OCPanel.swift','-o',target/'构建/OCPanel'],check=True)
info=dict(CFBundleIconFile='AppIcon',CFBundleName='河狸工坊',CFBundleDisplayName='河狸工坊',CFBundleIdentifier='org.legionopen.beaver.workshop',CFBundleShortVersionString='0.1.15',CFBundleVersion='2026121902',CFBundleExecutable=binary.name,CFBundlePackageType='APPL',NSHighResolutionCapable=True,LSMinimumSystemVersion='14.0',LSUIElement=True)
(c/'Info.plist').write_bytes(plistlib.dumps(info))
if not binary.exists() or (src/'mac/Main.swift').stat().st_mtime>binary.stat().st_mtime:
 subprocess.run(['swiftc','-disallow-use-new-driver','-swift-version','5','-target','arm64-apple-macosx14.0','-module-cache-path','构建/模块','-framework','WebKit','-framework','AppKit',src/'mac/Main.swift','-o',binary],check=True)
subprocess.run(['codesign','--force','--deep','--sign','-',app],check=True)
subprocess.run(['codesign','--verify','--strict','--deep',app],check=True)
print('signature ok',binary)
