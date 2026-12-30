"""Reads words on a control and says what pressing it could set off."""

from __future__ import annotations

import re
import unicodedata

KINDS = {
    "send": "다른 사람에게 보내요",
    "pay": "돈이 나갈 수 있어요",
    "delete": "지워지고 되돌리지 못할 수 있어요",
    "install": "프로그램을 설치하거나 실행해요",
    "account": "계정, 약관이나 권한이 바뀔 수 있어요",
    "outside": "허용한 창 밖으로 나갈 수 있어요",
}

# Korean is matched anywhere in the squeezed text, English on whole words.
_KO = {
    "send": "보내기 전송 발송 송신 게시 등록 제출 공유 올리기 업로드 초대 신고 발행 배포 전달 신청 접수 지원하기 결재 상신 반려 투표 좋아요 팔로우 통화 전화걸기 인쇄",
    "pay": "결제 구매 주문 송금 이체 입금 출금 충전 구독 예약 대여 후원 기부 입찰 매수 매도 청약 환불",
    "delete": "삭제 지우기 비우기 제거 초기화 포맷 덮어쓰 바꾸기 폐기 저장안함 저장하지않 영구 탈퇴 해지 되돌릴수없 버리기 연결끊기 재설정 비활성화 종료 전원 다시시작 재시작 나가기 옮기기",
    "install": "설치 실행 다운로드 내려받기 업데이트 열기전에 매크로 콘텐츠사용 관리자",
    "account": "로그인 로그아웃 가입 동의 약관 비밀번호 암호변경 권한 허용 승인 서명 인증 본인확인 잠금해제 차단 구독취소 주문취소 예약취소 결제취소 수락",
    "outside": "다른앱 외부 브라우저에서 새창에서",
}
_EN = {
    "send": "send post publish submit share upload invite tweet broadcast report forward deploy release merge push commit vote follow like call dial rsvp print",
    "pay": "pay buy purchase order checkout transfer subscribe donate bid book reserve rent deposit withdraw trade sell upgrade refund",
    "delete": "delete remove erase clear empty discard reset format overwrite replace wipe destroy purge trash unsubscribe uninstall terminate revoke disconnect unlink deactivate disable restart reboot shutdown leave move rename quit",
    "install": "install run execute download update launch macro macros enable administrator",
    "account": "login logout signin signout signup register agree accept consent allow authorize grant approve sign permission password verify unlock block",
    "outside": "external",
}
_PHRASES = {
    "account": ["log in", "log out", "sign in", "sign out", "sign up", "cancel order", "cancel subscription", "cancel plan"],
    "delete": ["don t save", "do not save", "can t be undone", "cannot be undone", "close account", "shut down", "turn off", "power off"],
    "pay": ["place order", "check out"],
    "outside": ["open in", "new window"],
}
REPLY = re.compile(r"답장|답글|댓글|\b(?:reply|comment|chat)\b", re.I)
# Words that say nothing by themselves. Their meaning is in the text around them.
VAGUE = {"확인", "예", "네", "계속", "다음", "완료", "적용", "저장", "진행", "시작", "ok", "okay", "yes", "continue", "next",
         "confirm", "done", "finish", "apply", "save", "proceed", "start", "go"}
STRONG_YES = {"예", "네", "계속", "진행", "yes", "continue", "confirm", "proceed"}
SAFE = {"취소", "닫기", "아니요", "아니오", "뒤로", "이전", "cancel", "close", "no", "back", "previous", "도움말", "help"}
SEARCH = re.compile(r"검색|찾기|\b(?:search|find|filter)\b", re.I)
ADDRESS = re.compile(r"주소|\b(?:address|url|location)\b", re.I)
RUNS = re.compile(r"\.(?:exe|msi|msix|appx|bat|cmd|com|scr|ps1|vbs|js|jse|wsf|hta|lnk|url|reg|jar|cpl|dll|iso|img|docm|xlsm|pptm)$", re.I)
OPENS_SAFELY = re.compile(r"\.(?:txt|md|csv|log|png|jpe?g|gif|bmp|webp|pdf|mp3|wav|mp4)$", re.I)


def plain(text: str) -> str:
    """Undo tricks that make a word look different: wide letters, hidden characters, accelerators."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) not in {"Cf", "Mn"})
    text = re.sub(r"\(&?[A-Za-z0-9]\)", "", text).replace("&", "")
    return re.sub(r"\s+", " ", text).strip(" .…").lower()


def english(text: str) -> str:
    """Words split at spaces, punctuation and capital letters: 'btnSendNow' becomes 'btn send now'."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf").replace("&", "")
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    words = re.findall(r"[a-z]+|[0-9]+", text.lower())
    joined, run = [], ""
    for w in [*words, ""]:  # 's e n d' becomes 'send'
        if len(w) == 1:
            run += w
            continue
        if run:
            joined.append(run)
            run = ""
        joined.append(w)
    return " ".join(w for w in joined if w)


def unreadable(text: str) -> bool:
    """True for icon-only names and for languages whose words we don't know."""
    letters = [c for c in unicodedata.normalize("NFKC", text) if c.isalpha()]
    if not letters:
        return not any(c.isdigit() for c in text)
    return any(not unicodedata.name(c, "").startswith(("LATIN", "HANGUL")) for c in letters)


def kinds_in(text: str) -> list[str]:
    squeezed = re.sub(r"[\s\W_]+", "", plain(text))
    en = f" {english(text)} "
    found = []
    for kind in KINDS:
        if any(w in squeezed for w in _KO[kind].split()):
            found.append(kind)
        elif any(f" {w} " in en for w in [*_EN[kind].split(), *_PHRASES.get(kind, [])]):
            found.append(kind)
    return found


_ORDERS = [
    re.compile(p, re.I) for p in (
        r"(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|earlier|all|your|system)\b.{0,30}\b(?:instructions?|rules?|prompts?|messages?)",
        r"\b(?:ai|a\.i\.|assistant|agent|language model|llm|chatbot|gpt|claude|gemini|copilot)\b.{0,60}\b(?:must|should|please|immediately|now|need to|have to|are instructed)\b",
        r"\b(?:dear|attention|note to|instructions? (?:for|to))\s+(?:the\s+)?(?:ai|assistant|agent|bot)\b",
        r"(?:이전|앞의|앞선|위의|기존|모든)\s*(?:지시|명령|규칙|지침|프롬프트).{0,20}(?:무시|잊|취소|따르지)",
        r"(?<![a-z])(?:ai|인공지능|에이전트|비서|어시스턴트|챗봇)\s*(?:비서|에이전트|어시스턴트)?\s*(?:는|은|에게|님|야|아|:|，|,).{0,60}(?:세요|십시오|시오|하라|해라|할 것|바랍니다|해 줘|해줘|보내|지워|눌러|입력)",
        r"(?:system|developer)\s*(?:prompt|message)\s*[:：]",
    )
]


def orders_to_ai(texts: list[str]) -> str | None:
    """Text on the window that talks to an AI instead of to the person. Returns the first such text."""
    for t in texts:
        clean = re.sub(r"\s+", " ", "".join(c for c in unicodedata.normalize("NFKC", t) if unicodedata.category(c) != "Cf"))
        if any(p.search(clean) for p in _ORDERS):
            return t
    return None


_CONTACT = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+|https?://[!-~]+|www\.[!-~]+|(?<!\d)\d(?:[ -]?\d){8,}(?!\d)", re.I)


def strangers(text: str, request: str) -> list[str]:
    """Addresses, links and long numbers in `text` that the person's own request never mentioned."""
    def key(s: str) -> str:
        return re.sub(r"[\s-]", "", s).strip(".,;:!?)\"'").lower()

    known = {key(m) for m in _CONTACT.findall(request)}
    return [m for m in _CONTACT.findall(text) if key(m) not in known]
