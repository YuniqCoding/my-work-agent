// 파일 저장/수정 전, 지정한 외래어가 들어 있으면 저장을 막고
// 쉬운 우리말로 바꾸라는 사유를 되돌려 주는 PreToolUse 훅.
// 표준입력으로 훅 JSON을 받아, 막을 때만 결정 JSON을 표준출력으로 낸다.

const WORDS = {
  '오픈': '문 엶 · 개점 · 공개',
  '이벤트': '행사',
  '프로모션': '판촉 · 할인 행사',
  '스페셜': '특별',
  '얼리버드': '사전 예약',
};

let raw = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { raw += chunk; });
process.stdin.on('end', () => {
  let input;
  try {
    input = JSON.parse(raw);
  } catch {
    process.exit(0); // 입력을 못 읽으면 조용히 통과시킨다
  }

  const ti = input.tool_input || {};

  // .claude 폴더(설정·훅·규칙 자체)는 검사에서 제외한다.
  // 그러지 않으면 이 규칙을 고치려는 수정까지 스스로 막힌다.
  if (/\.claude[/\\]/.test(ti.file_path || '')) process.exit(0);

  const text = [ti.content, ti.new_string].filter(Boolean).join('\n');
  const hits = Object.keys(WORDS).filter((w) => text.includes(w));
  if (hits.length === 0) process.exit(0);

  const guide = hits.map((w) => `${w} → ${WORDS[w]}`).join(', ');
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason:
        `이 파일에 외래어(${hits.join(', ')})가 들어 있어 저장을 막았습니다. ` +
        `그 외래어들을 쉬운 우리말로 바꿔라. (제안: ${guide})`,
    },
  }));
});
