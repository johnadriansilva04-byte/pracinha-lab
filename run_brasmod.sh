#!/usr/bin/env bash
# Roda uma simulação BRASMOD via EUROMOD EM_ExecutableCaller
# Uso: ./run_brasmod.sh <SYS> <DATA> [tag]
# Ex.: ./run_brasmod.sh BRA_2022 BR_2022_a1
set -e

EMROOT="C:\Bunker\pracinha-lab\BRASMOD\BRASMOD_v1.0"
SYS="${1:-BRA_2022}"
DATA="${2:-BR_2022_a1}"
TAG="${3:-run_$(date +%Y%m%d_%H%M%S)}"

# 1) resolve IDs no arquivo de tradução
IDS=$(python - "$EMROOT" "$SYS" "$DATA" <<'PY'
import re, sys
root, sysname, dataname = sys.argv[1:4]
data = open(root + r'\EM3Translation\XMLParam\Countries\br\br.xml', encoding='utf-8-sig').read()
sysid = did = ''
for m in re.finditer(r'<SYS>.*?</SYS>', data, re.S):
    b = m.group(0)
    if f'<Name>{sysname}</Name>' in b:
        sysid = re.search(r'<ID>([^<]+)</ID>', b).group(1)
for m in re.finditer(r'<DATA>.*?</DATA>', data, re.S):
    b = m.group(0)
    if f'<Name>{dataname}</Name>' in b:
        did = re.search(r'<ID>([^<]+)</ID>', b).group(1)
        break
print(sysid, did)
PY
)
SYSID=$(echo $IDS | cut -d' ' -f1)
DATAID=$(echo $IDS | cut -d' ' -f2)
echo "sys=$SYS ($SYSID) data=$DATA ($DATAID)"

# 2) gera EMConfig dedicado
CFG="$EMROOT/XMLParam/Temp/EMConfig_${TAG}.xml"
SYSID="$SYSID" DATAID="$DATAID" python - "$CFG" "$EMROOT" <<'PY'
import os, sys
cfg, root = sys.argv[1:3]
tpl = open(root + r'\XMLParam\Temp\EMConfig_pracinha.xml', encoding='utf-8').read()
tpl = tpl.replace('<DATASET_ID>f9f3e967-19b6-48c6-bd8d-01988b678230</DATASET_ID>', f'<DATASET_ID>{os.environ["DATAID"]}</DATASET_ID>')
tpl = tpl.replace('<SYSTEM_ID>a7a7627a-6c4e-4619-926b-6a7a0469ffd8</SYSTEM_ID>', f'<SYSTEM_ID>{os.environ["SYSID"]}</SYSTEM_ID>')
open(cfg, 'w', encoding='utf-8').write(tpl)
print('config:', cfg)
PY

# 3) roda
"C:\Program Files\EUROMOD\Executable\EM_ExecutableCaller.exe" \
  -config "$CFG" \
  -emPath "$EMROOT" \
  -sys "$SYS" -data "$DATA" \
  -dataPath "$EMROOT/Input" \
  -outPath "$EMROOT/Output" \
  -globalPath "$EMROOT/XMLParam/Config"
