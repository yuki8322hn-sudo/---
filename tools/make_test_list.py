"""テストの一覧（何をテストしたか）を作る（12/04 打ち合わせ「何のテストをしたか一覧で見せる」）。

使い方（アプリ/ で）:  uv run python tools/make_test_list.py
→ ../テスト一覧.md（入退室通知システム のフォルダ）に書く。
テストの中の説明（docstring）と、パラメータ（いくつの値で試したか）を読んで表にする。
テストを足したら、もう一度動かせば一覧も新しくなる。
"""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
OUT = APP.parent / "テスト一覧.md"

GROUPS = [
    ("中身のテスト（pytest・単体テスト）", "tests", "画面を使わずに、処理（受付・メール・設定など）を1つずつ確かめる。"),
    ("画面のテスト（Playwright・画面テスト／シナリオテスト）", "tests_e2e", "アプリをブラウザで動かし、人のかわりに押したり打ったりして確かめる。"),
]
FILE_TITLE = {
    "test_reception.py": "受付（入室・退室の判定）",
    "test_ijou_reception.py": "受付：ありえない値・境目（12/04 追加）",
    "test_today.py": "今日の状況（B3）",
    "test_history.py": "履歴と CSV（B7）",
    "test_students.py": "生徒の登録（B4・B5）",
    "test_settings.py": "設定（B8）",
    "test_ijou_settings_students.py": "設定・生徒：ありえない値（12/04 追加）",
    "test_mailer_backup_pin.py": "メール・バックアップ・暗証番号",
    "test_ijou_mail_misc.py": "メール・カード・QR・履歴：分岐とこわれた入力（12/04 追加）",
    "test_cards.py": "QR カード（B6）",
    "test_qr.py": "カメラの絵から QR を読む",
    "test_a_uketsuke.py": "受付の画面（A1〜A3）",
    "test_a_camera.py": "受付：カメラで QR を読む",
    "test_b_kanri.py": "管理の画面（B1〜B8）",
    "test_c_scenario.py": "シナリオテスト（人の行動パターン）",
}


def n_cases(fn: ast.FunctionDef) -> int:
    n = 1
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "parametrize" and len(d.args) >= 2:
            if isinstance(d.args[1], (ast.List, ast.Tuple)):
                n *= len(d.args[1].elts)
    return n


def main():
    lines = ["# テスト一覧（入退室通知システム）", "",
             "`tools/make_test_list.py` が、テストのコードの説明から自動で作った一覧。", ""]
    total_fn = total_case = 0
    body = []
    for title, folder, about in GROUPS:
        body += [f"## {title}", "", about, ""]
        for f in sorted((APP / folder).glob("test_*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            tests = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
            if not tests:
                continue
            body += [f"### {FILE_TITLE.get(f.name, f.name)}（`{folder}/{f.name}`）", "",
                     "| No | テスト | 何を確かめるか | 試した数 |", "|---|---|---|---|"]
            for i, t in enumerate(tests, 1):
                doc = (ast.get_docstring(t) or "").strip().split("\n")
                what = " ".join(x.strip() for x in doc if x.strip()).replace("|", "／") or "（説明なし）"
                c = n_cases(t)
                total_fn += 1
                total_case += c
                body.append(f"| {i} | `{t.name}` | {what} | {c} |")
            body.append("")
    lines += [f"- テストの数：**{total_fn}**（値を変えて試した分を数えると **{total_case}** 通り）", ""] + body
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("書きました:", OUT, total_fn, total_case)


if __name__ == "__main__":
    main()
