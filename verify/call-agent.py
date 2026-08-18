#!/usr/bin/env python3
"""verify(검증) 칸 담당자를 실제로 부르는 자리.

화면에서 넘어온 글 한 덩어리를 받아, `.claude/agents/verify.md`에 적힌 역할 지시문
그대로 담당자를 부르고, 담당자가 처리한 결과를 내놓습니다.

쓰는 법:
    python verify/call-agent.py verify/input-sample.md
    python verify/call-agent.py --text "핵심 세 줄 ..."
    Get-Content verify/input-sample.md | python verify/call-agent.py
    python verify/call-agent.py verify/input-sample.md --out verify/result.md
    python verify/call-agent.py --serve   (screen.html 화면에서 버튼으로 부르기)

열쇠(ANTHROPIC_API_KEY)는 팀 폴더 맨 위 `.env`에서 읽습니다.
열쇠 값은 이 파일에 적지 않습니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anthropic

MODEL = "claude-opus-5"
MAX_TOKENS = 16000

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = REPO_ROOT / ".env"
ROLE_FILE = REPO_ROOT / ".claude" / "agents" / "verify.md"


def read_api_key() -> str:
    """열쇠를 찾습니다. 환경변수가 먼저, 없으면 팀 폴더 맨 위 .env를 읽습니다."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key

    if not ENV_FILE.exists():
        sys.exit(f"열쇠를 찾지 못했습니다. 파일이 없습니다: {ENV_FILE}")

    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        if name.strip() == "ANTHROPIC_API_KEY":
            key = value.strip().strip('"').strip("'")
            break

    if not key:
        sys.exit(f"ANTHROPIC_API_KEY 값이 비어 있습니다: {ENV_FILE}")
    return key


def load_role_prompt() -> str:
    """역할 지시문을 그대로 읽습니다. 맨 앞 설정 묶음(---)만 걷어냅니다."""
    if not ROLE_FILE.exists():
        sys.exit(f"역할 지시문 파일이 없습니다: {ROLE_FILE}")

    text = ROLE_FILE.read_text(encoding="utf-8")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            text = parts[2]
    return text.strip()


def read_material(args: argparse.Namespace) -> str:
    """화면에서 넘어온 글 한 덩어리를 받습니다."""
    if args.text is not None:
        material = args.text
    elif args.file:
        path = Path(args.file)
        if not path.exists():
            sys.exit(f"재료 파일이 없습니다: {path}")
        material = path.read_text(encoding="utf-8")
    elif not sys.stdin.isatty():
        material = sys.stdin.read()
    else:
        sys.exit("받을 글이 없습니다. 파일 경로를 주거나 --text 로 글을 넘겨주세요.")

    material = material.strip()
    if not material:
        sys.exit("받은 글이 비어 있습니다.")
    return material


def call_agent(material: str, role_prompt: str, api_key: str) -> str:
    """담당자를 부르고, 처리한 결과를 글로 받아옵니다."""
    client = anthropic.Anthropic(api_key=api_key)

    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=role_prompt,
            thinking={"type": "adaptive"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": material}],
        )
    except anthropic.AuthenticationError:
        sys.exit("열쇠가 올바르지 않습니다. .env의 ANTHROPIC_API_KEY 값을 확인해 주세요.")
    except anthropic.RateLimitError:
        sys.exit("요청이 몰려 잠시 받아주지 않습니다. 조금 뒤에 다시 시도해 주세요.")
    except anthropic.APIStatusError as error:
        sys.exit(f"담당자를 부르지 못했습니다. (응답 코드 {error.status_code})")
    except anthropic.APIConnectionError:
        sys.exit("연결하지 못했습니다. 인터넷 상태를 확인해 주세요.")

    if response.stop_reason == "refusal":
        sys.exit("담당자가 이 요청은 처리하지 않았습니다. 재료 내용을 확인해 주세요.")

    result = "\n".join(
        block.text for block in response.content if block.type == "text"
    ).strip()

    if not result:
        sys.exit("담당자가 내놓은 결과가 비어 있습니다.")
    return result


def serve(port: int) -> None:
    """화면(screen.html)을 띄우고, 화면에서 넘어온 글을 담당자에게 넘깁니다."""
    role_prompt = load_role_prompt()
    api_key = read_api_key()
    screen_file = Path(__file__).resolve().parent / "screen.html"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # 접속 기록은 남기지 않습니다
            pass

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: dict, code: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(code, body, "application/json; charset=utf-8")

        def do_GET(self) -> None:
            if self.path in ("/", "/screen.html"):
                if not screen_file.exists():
                    self._send(404, "화면 파일이 없습니다.".encode("utf-8"),
                               "text/plain; charset=utf-8")
                    return
                self._send(200, screen_file.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send(404, "없는 주소입니다.".encode("utf-8"),
                           "text/plain; charset=utf-8")

        def do_POST(self) -> None:
            if self.path != "/run":
                self._send_json({"error": "없는 주소입니다."}, 404)
                return

            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8") if length else ""
            try:
                material = (json.loads(raw).get("text") or "").strip()
            except (json.JSONDecodeError, AttributeError):
                material = ""

            if not material:
                self._send_json({"error": "받은 글이 비어 있습니다."}, 400)
                return

            try:
                result = call_agent(material, role_prompt, api_key)
            except SystemExit as stop:
                self._send_json({"error": str(stop)}, 502)
                return

            self._send_json({"result": result})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"화면을 열어주세요: http://127.0.0.1:{port}/")
    print("멈추려면 Ctrl+C 를 누르세요.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n멈췄습니다.")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="verify 칸 담당자를 불러 넘겨받은 글을 처리합니다."
    )
    parser.add_argument("file", nargs="?", help="재료 파일 경로 (예: verify/input-sample.md)")
    parser.add_argument("--text", help="파일 대신 글을 바로 넘길 때 씁니다")
    parser.add_argument("--out", help="결과를 저장할 파일 경로 (없으면 화면에 표시)")
    parser.add_argument("--serve", action="store_true",
                        help="screen.html 화면을 띄우고 버튼으로 담당자를 부릅니다")
    parser.add_argument("--port", type=int, default=8765, help="화면 주소의 번호 (기본 8765)")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.serve:
        serve(args.port)
        return

    material = read_material(args)
    role_prompt = load_role_prompt()
    api_key = read_api_key()

    result = call_agent(material, role_prompt, api_key)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result + "\n", encoding="utf-8")
        print(f"결과를 저장했습니다: {out_path}")
    else:
        print(result)


if __name__ == "__main__":
    main()
