import argparse, getpass, os, sys
from pathlib import Path

import security
from doctypes import TYPES
from graph import approve, run

def load_env(path=Path(__file__).parent / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"'))

def main():
    load_env()
    p = argparse.ArgumentParser(description="مراجعة وصياغة المستندات القانونية")
    p.add_argument("file")
    p.add_argument("--role", default="author", choices=list(security.ROLES))
    p.add_argument("--type", default="memo", choices=list(TYPES))
    a = p.parse_args()
    if a.role in security.ROLE_CODES and not security.authenticate(a.role, getpass.getpass("Access code: ")):
        sys.exit("Access denied")
    try:
        text = Path(a.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"تعذرت قراءة الملف: {type(e).__name__}")
    r = run(text, a.role, a.type)
    print("الحالة:", r["status"])
    for issue in r.get("issues", []):
        print(" -", issue)
    print("المؤشرات:", r["metrics"])
    if not r.get("draft"):
        return
    out = Path("output")
    out.mkdir(exist_ok=True)
    path = out / "draft.txt"
    path.write_text(r["draft"], encoding="utf-8")
    print(f"\n{r['draft']}\nحفظت المسودة في {path}")
    if r["status"] == "pending_approval" and security.allowed(a.role, "approve"):
        answer = input("عدل الملف إن أردت ثم اكتب y للاعتماد: ").strip().lower()
        status, edits = approve(r, path.read_text(encoding="utf-8"), a.role, answer == "y")
        print("قرار المراجع:", status, "| عدد الأسطر المعدلة:", edits)

if __name__ == "__main__":
    main()
