"""[서버] 인스턴스 목록에 남은 실험 세트(exp2026)의 옛 사본을 지운다.

세트를 다시 만들어 rsync 로 보내도, 웹에서 "목록에 저장" 했거나 세트 인스턴스로 실행했을 때 생긴 사본
(web/data/instances/exp2026_*.json) 은 그대로 남는다. 그 사본으로 실행하면 옛 데이터로 돌아간다.
지금 세트와 내용(파라미터 · 작업 순서)이 다른 사본만 지운다. 지난 실행 기록은 각자 인스턴스를 품고 있어 그대로 열린다.

    python3 deploy/clean_set_copies.py            # 지움
    python3 deploy/clean_set_copies.py --dry-run  # 지울 것만 보여 줌
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRY = "--dry-run" in sys.argv


def key(d):
    return json.dumps([d.get("params"), d.get("block"), d.get("seq_sc"), d.get("seq_lc")], sort_keys=True)


cur = {}
for f in glob.glob(os.path.join(ROOT, "web", "data", "instance_sets", "exp2026_*h", "exp2026_*.json")):
    d = json.load(open(f, encoding="utf-8"))
    cur[d["id"]] = key(d)
if not cur:
    sys.exit("세트(web/data/instance_sets/exp2026_3h · 5h)가 없습니다. 먼저 Mac 에서 rsync 로 보내세요.")

old = keep = 0
for f in sorted(glob.glob(os.path.join(ROOT, "web", "data", "instances", "exp2026_*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    base = str(d.get("id", "")).split("__")[0]
    if cur.get(base) == key(d):
        keep += 1
        continue
    old += 1
    print(("지울 것 " if DRY else "삭제 ") + os.path.relpath(f, ROOT))
    if not DRY:
        os.remove(f)
print(f"옛 사본 {old}개 {'(지우지 않음)' if DRY else '삭제'}, 지금 세트와 같은 사본 {keep}개 유지")
