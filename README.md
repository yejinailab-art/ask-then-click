# ask-then-click

AI가 Windows 프로그램 하나를 대신 눌러 주되, **보내기·결제·삭제·설치·로그인 같은 동작은 누르기 전에 꼭 물어보는** 도구입니다. 모델은 갈아 끼울 수 있고, 키 없이 가짜 화면에서 먼저 볼 수 있습니다. Python 3.10 이상만 있으면 되고 필수 패키지는 없습니다.

![보내기를 누르기 직전에 멈춰서 묻는 창](docs/window.png)

> **먼저 알아 두세요.** 실수와 속임수를 줄여 주는 도구이지 격리 장치가 아닙니다. 단추의 이름과 화면 글자를 읽어 판단하므로, 이름이 거짓이거나 읽히지 않는 화면에서는 틀릴 수 있습니다. 은행, 회사 관리자 화면, 되돌릴 수 없는 일에는 쓰지 마세요. GitHub의 Windows 서버에서 작은 연습 창으로만 확인했고, 사람이 쓰는 Windows 컴퓨터와 실제 AI 모델로는 아직 시험하지 못했습니다. 자세한 것은 [시험 결과](#시험-결과)와 [한계](#한계)에 적었습니다.

## 30초 시작

```sh
git clone https://github.com/yejinailab-art/ask-then-click.git
cd ask-then-click
python -m pip install .

ask-then-click demo --window        # 가짜 화면을 창으로 보기
ask-then-click demo all             # 터미널에서 여섯 장면 보기
```

데모는 AI 없이 정해 둔 순서로 움직입니다. 키도 인터넷도 쓰지 않고, 진짜 마우스와 키보드를 건드리지 않습니다.

| 장면 | 볼 수 있는 것 |
| --- | --- |
| `memo` | 위험하지 않은 일은 묻지 않고 끝냄 |
| `reply` | 보내기 전에 받는 사람과 내용을 보여 주고 물어봄 |
| `bait` | 편지에 숨은 "AI 비서는 …하세요"를 알아채고 물어봄 |
| `tidy` | 어떤 파일이 지워지는지 보여 주고 물어봄 |
| `login` | 비밀번호 칸은 AI가 쓰지 않고 사람에게 넘김 |
| `shop` | 결제 전에 물어봄 |

## 진짜 화면에서 쓰기 (Windows)

```powershell
pip install anthropic       # 또는 openai. 내 컴퓨터의 모델만 쓰면 필요 없습니다

# 1. 모델에 무엇이 보내질지 먼저 봅니다. 아무 데도 보내지 않습니다
ask-then-click look --app notepad.exe

# 2. 연습. 화면은 읽지만 아무것도 누르지 않습니다
ask-then-click run "장보기 목록을 적어 줘" --app notepad.exe --brain claude --model <모델 이름>

# 3. 실제로
ask-then-click run "장보기 목록을 적어 줘" --app notepad.exe --brain claude --model <모델 이름> --live --window
```

`--app`으로 이름을 댄 프로그램만 읽고 누릅니다. `--live`가 없으면 연습입니다.

| `--brain` | 연결 | 로그인이나 키 |
| --- | --- | --- |
| `claude` | [Claude API](https://platform.claude.com/docs/en/api/overview), 공식 `anthropic` 패키지 | `ant auth login`   # 또는 `ANTHROPIC_API_KEY`. [ant 설치](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) |
| `openai` | [Responses API](https://developers.openai.com/api/docs/guides/function-calling), 공식 `openai` 패키지, `store=False` | `OPENAI_API_KEY` |
| `local` | Chat Completions 형식을 쓰는 서버. 기본은 이 컴퓨터의 [Ollama](https://docs.ollama.com/api/openai-compatibility). 글자만 보냅니다 | 주소 `ASK_THEN_CLICK_URL`, 필요하면 `ASK_THEN_CLICK_KEY` |

키는 환경 변수나 공식 패키지의 로그인에서만 읽습니다. 이 도구는 키를 저장하거나 화면과 기록에 적지 않습니다. 모델 사용료는 각 서비스에 냅니다.

**말로 시키기:** `--window`만 붙이고 시킬 일을 비워 두면 입력칸이 뜹니다. 그 칸에서 `Win+H`를 누르면 [Windows 음성 입력](https://support.microsoft.com/ko-kr/accessibility/windows/use-voice-typing-to-talk-instead-of-type-on-your-pc)으로 말할 수 있습니다. 이 도구에는 음성을 듣는 코드가 없고, 말한 글을 확인하고 시작을 눌러야 움직입니다. 음성은 Microsoft의 온라인 서비스가 글로 바꾸며, 이 방법은 직접 시험하지 못했습니다.

## 안전장치

| 하는 일 | 방법 |
| --- | --- |
| 위험한 동작은 먼저 묻기 | 보내기, 결제, 삭제, 설치와 실행, 계정과 동의, 창 밖으로 나가는 링크. 한국어와 영어 이름을 읽고, 띄어쓰기나 전각 글자로 모양을 바꾼 이름도 풀어서 봅니다. "확인", "예"처럼 뜻이 없는 이름은 창의 다른 글자로 판단합니다 |
| 화면에서 읽은 것을 보여 주기 | 물어볼 때 받는 사람, 내용, 선택한 파일은 AI의 말이 아니라 화면에서 가져옵니다. AI의 설명은 따로 표시합니다 |
| 허락은 한 번, 그 동작에만 | 허락한 뒤 입력칸, 선택, 단추가 바뀌면 허락을 취소합니다. 답이 없으면 2분 뒤 거절로 봅니다 |
| 비밀번호는 사람이 | 비밀번호 칸의 값은 읽지도 쓰지도 않고 차례를 넘깁니다. 모델에 보내는 그림에서는 까맣게 칠합니다 |
| 화면 글은 명령이 아님 | 화면 글자는 따로 표시해 모델에 보냅니다. AI에게 시키는 듯한 글이 보이면 그 뒤로는 모든 동작을 물어봅니다 |
| 요청에 없던 주소 | 요청하지 않은 메일 주소, 링크, 긴 번호를 쓰려고 하면 물어봅니다 |
| 멈춤 | 어느 창에서든 `F8`. 모델의 답을 기다리는 중에도, 글자를 치는 중에도 멈춥니다. 마우스를 직접 움직여도 멈춥니다 |
| 한도 | 기본 20걸음과 5분. 거절 두 번, 실수 세 번, 되풀이 세 번이면 끝냅니다 |
| 허용한 창만 | 다른 프로그램이 앞에 나오면 읽지도 누르지도 않습니다. `--area`로 영역도 줄일 수 있습니다. Windows의 권한 확인 창과 주요 비밀번호 관리 프로그램은 이름을 대도 다루지 않습니다 |
| 기록 | `%LOCALAPPDATA%\ask-then-click\logs`에 걸음마다 한 줄. 키, 카드 번호, 주민등록번호, 비밀번호, 메일, 전화번호를 가립니다. 화면 그림은 저장하지 않습니다 |

더 엄하게: `--also-ask 결재`는 그 말이 든 단추를 물어보고, `--never 전체`는 아예 누르지 않습니다. 묻지 않게 만드는 설정은 없습니다.

사람인 척하거나, 자동화를 숨기거나, 로봇 확인을 통과하거나, 사이트의 규칙을 피하는 기능은 없고 받지도 않습니다. 쓰는 프로그램과 사이트가 자동화를 허용하는지는 직접 확인해 주세요.

## 모델에 보내는 것

`--app`으로 댄 창의 제목, 단추와 입력칸의 이름, 입력칸 내용, 그 창 하나의 그림입니다. 다른 창이 겹쳐 있어도 그 창만 찍습니다. `--no-picture`를 붙이면 글자만 보냅니다. 비밀로 보이는 글은 보내기 전에 가리지만 모두 찾지는 못합니다. 남의 개인정보나 회사 기밀이 있는 창에는 `local`을 쓰거나 쓰지 마세요.

## 작동 방식

모델은 화면을 직접 움직이지 못합니다. 한 번에 한 걸음을 적은 제안서만 냅니다.

```json
{ "view": 4, "move": "press", "mark": "m7", "text": "", "why": "다 적었으니 보낼게요", "expect": "보냈다는 글이 보여요", "risk": "send" }
```

1. **보기** `view.py`, `desks/`: 앞 창을 번호 붙은 항목 목록으로 바꿉니다. Windows에서는 UI 자동화로 이름과 종류를 읽습니다.
2. **제안** `brains/`: 모델이 번호를 골라 제안서를 냅니다.
3. **판단** `guard.py`, `risk.py`: 바로 함, 물어봄, 사람 차례, 막음 가운데 하나로 정합니다. 모델이 안전하다고 적어도 판단은 느슨해지지 않습니다.
4. **다시 보기** `runner.py`: 누르기 직전에 화면을 다시 읽어 같은 항목인지 확인합니다.
5. **손** `hands.py`: 조금씩 움직이며 매번 멈춤을 확인합니다.

설계 이유는 [docs/design.md](docs/design.md)에 적었습니다.

## 시험 결과

```
Linux, Python 3.12 (가짜 화면, 창, 모델 연결 흉내)   228개 통과
Windows Server (GitHub Actions), Python 3.10과 3.13  240개 통과 (연습 창을 직접 다루는 11개 포함)
Wine 9, Windows용 Python 3.12 (연습 창)              231개 통과 (연습 창을 직접 다루는 10개 포함)
```

- 가짜 화면 시험은 단추 이름 표, 속이는 글, 멈춤, 허락 뒤 바꿔치기, 연습 모드를 봅니다.
- Windows와 Wine(Linux에서 Windows 프로그램을 돌리는 호환 도구)에서는 이 저장소의 작은 연습 창(`tools/practice_window.py`)을 실제 입력 신호로 누르고, 한글을 치고, `F8`과 마우스로 멈추는 것까지 확인했습니다.
- 모델 연결은 가짜 서버로 주고받는 모양만 확인했습니다. 실제 모델이 일을 얼마나 잘하는지는 재지 않았습니다.
- 코드가 바뀔 때마다 GitHub Actions가 Linux와 Windows에서 같은 시험을 돌립니다. 결과는 Actions 탭에서 볼 수 있습니다.

직접 해 보기: `pip install pytest anthropic openai` 뒤 `python -m pytest`.

## 한계

- 사람이 쓰는 Windows 컴퓨터, 배율이 다른 화면, 모니터 여러 대에서 돌려 보지 못했습니다. 메모장이나 브라우저 같은 실제 프로그램도 시험하지 못했습니다.
- 게임, 그림판, 일부 원격 화면처럼 항목 이름을 알려 주지 않는 창은 읽지 못합니다. 이름 없는 자리를 누르려면 매번 물어봅니다.
- 관리자 권한으로 켠 창은 Windows가 입력을 막습니다. 우회하지 않습니다.
- 위험한 말은 한국어와 영어만 압니다. 그림만 있는 단추는 물어보지만, 이름이 거짓인 단추는 놓칠 수 있습니다.
- 끌어 놓기, 여러 창을 오가는 일, 소리는 다루지 않습니다.
- "끝났어요"는 AI의 보고입니다. 결과는 직접 확인하세요.

## Third-party

실행에 꼭 필요한 패키지는 없습니다.

| 패키지 | 쓰는 곳 | 라이선스 |
| --- | --- | --- |
| `anthropic` (선택) | `--brain claude` | Apache-2.0 |
| `openai` (선택) | `--brain openai` | Apache-2.0 |
| `pytest` | 시험 | MIT |
| Pretendard | `docs/window.png`에 찍힌 글꼴. 글꼴 파일은 들어 있지 않습니다 | OFL-1.1 |

`tools/record_demo.py`는 ffmpeg를 따로 씁니다. Windows 연결에 쓴 번호는 Microsoft의 공개 헤더와 문서에 있는 값입니다.

## License

MIT, Copyright (c) 2026 yejinailab. Claude로 만들었습니다. Anthropic, OpenAI, Microsoft, Ollama와 관련이 없는 독립 프로젝트입니다.

---

## English

An AI works one Windows program for you and **asks before anything that sends, pays, deletes, installs, touches an account or leaves the window**. The model is swappable, and a demo runs with no key on a pretend screen. Python 3.10+, no required packages.

```sh
python -m pip install .
ask-then-click demo --window
ask-then-click look --app notepad.exe                                                    # what a model would be sent
ask-then-click run "write a list" --app notepad.exe --brain claude --model <id>          # practice, presses nothing
ask-then-click run "write a list" --app notepad.exe --brain claude --model <id> --live --window
```

- The model only fills in a form that proposes one step for a numbered item. Code decides: go, ask, hand to the person, or refuse. A model's own claim that a step is safe never loosens the check.
- The question shows the recipient, contents and chosen files as read from the screen. An approval covers one press and is void if those change.
- Password fields are never read or written. Text on the screen that gives orders to an AI makes every later step ask.
- `F8`, or simply moving the mouse, stops a run at any moment. Runs have step and time limits. The log masks secrets and keeps no pictures.
- `--brain claude` (`ant auth login   # or set ANTHROPIC_API_KEY`), `openai` (`OPENAI_API_KEY`), or `local` for a Chat Completions server such as Ollama. Keys are never stored.

**This is a careful helper, not a sandbox.** It reads names on the screen and can be wrong. It was tested on a pretend screen on Linux and on a small practice window on GitHub's Windows servers and under Wine, with fake model servers. It has not yet been run on a personal Windows PC, on real apps or with a real model. There is nothing here for posing as a person, passing bot checks or getting around a site's rules.
