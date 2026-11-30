import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "static" / "romanize.js"

WORDS = {
    "물": "mul", "사람": "saram", "학교": "hakgyo", "의사": "uisa", "왜": "wae", "꽃": "kkot", "닭": "dak",
    "한국어": "hangugeo", "있어요": "isseoyo", "밖에": "bakke", "말이": "mari", "없어요": "eopseoyo",
    "읽어요": "ilgeoyo", "앉아": "anja", "읽고": "ilgo",
    "같이": "gachi", "굳이": "guji",
    "좋아요": "joayo", "좋고": "joko", "많아": "mana", "싫어": "sireo", "많다": "manta", "괜찮아요": "gwaenchanayo",
    "입니다": "imnida", "감사합니다": "gamsahamnida", "먹는": "meongneun", "놓는": "nonneun",
    "종로": "jongno", "국립": "gungnip", "신라": "silla", "설날": "seollal", "빨리": "ppalli",
    "안녕하세요": "annyeonghaseyo",
    "저는 학생이에요.": "jeoneun haksaengieyo.",
    "저___ 학생이에요": "jeo___ haksaengieyo",
    "1월 (일월)": "1wol (irwol)",
    "abc ㅋㅋ": "abc ㅋㅋ",
}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_revised_romanization():
    code = (f"const r = require({json.dumps(str(SCRIPT))});"
            f"console.log(JSON.stringify({json.dumps(list(WORDS))}.map(r)))")
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    assert dict(zip(WORDS, json.loads(out))) == WORDS
