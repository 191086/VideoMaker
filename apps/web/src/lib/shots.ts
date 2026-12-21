/**
 * 拆分镜头的纯逻辑（PRD §5.2.4）：把旁白按标点切成一句一句，再按选定的起点归成几段。
 * 不依赖 React / DOM，便于 node:test 直接跑。
 * 后端 app/services/projects.py::split_shot 是最终裁决：各段拼起来必须与原旁白一致（忽略空白）。
 */

// 句末标点：默认从这里拆开。
const MAJOR_END = /[。！？!?；;\n…]/;
// 逗号、顿号也是一处停顿，可以勾选为起点，但默认不在这里拆。
const ANY_END = /[。！？!?；;\n…，,、]/;

export interface Sentence {
  text: string;
  /** 停在句末标点（。！？；换行）上：默认从这里拆开；逗号、顿号处默认不拆，但可以勾选。 */
  major: boolean;
}

/** 按标点把旁白切成一句一句，标点留在句尾；连续标点（省略号、句号后面的换行）算同一处停顿。 */
export function splitSentences(text: string): Sentence[] {
  const sentences: Sentence[] = [];
  let current = "";
  for (let index = 0; index < text.length; index++) {
    const char = text[index]!;
    current += char;
    if (!ANY_END.test(char)) continue;
    let major = MAJOR_END.test(char);
    while (index + 1 < text.length && ANY_END.test(text[index + 1]!)) {
      index += 1;
      current += text[index]!;
      major = major || MAJOR_END.test(text[index]!);
    }
    sentences.push({ text: current, major });
    current = "";
  }
  // 末尾没有标点的残句自己算一句；只剩空白就并回上一句。
  if (current.trim()) sentences.push({ text: current, major: true });
  else if (sentences.length > 0) sentences[sentences.length - 1]!.text += current;
  return sentences.filter((sentence) => sentence.text.trim());
}

/**
 * 默认的拆法：句末标点之后拆开——上一句停在句末标点上，下一句就是新镜头的开头。
 * 第 0 句一定是第一个镜头的开头。
 */
export function defaultStarts(sentences: Sentence[]): boolean[] {
  return sentences.map((_, index) => index === 0 || sentences[index - 1]!.major);
}

/**
 * 按起点归段：starts[i] 为 true 表示第 i 句是一个新镜头的开头（第 0 句一定是）。
 * 只在各段的首尾去空白，段内的换行与空格原样保留。
 */
export function partsAt(sentences: Sentence[], starts: boolean[]): string[] {
  const parts: string[] = [];
  sentences.forEach((sentence, index) => {
    if (index === 0 || starts[index]) parts.push(sentence.text.trimStart());
    else parts[parts.length - 1] += sentence.text;
  });
  return parts.map((part) => part.trimEnd());
}

/** 预览用：时长按字数占比分摊（标点计入，每段至少 2 秒），与服务端口径一致。 */
export function shareDuration(part: string, totalChars: number, totalDuration: number): number {
  const chars = part.replace(/\s/g, "").length;
  if (totalChars <= 0) return totalDuration;
  return Math.max(2, Math.round(((totalDuration * chars) / totalChars) * 100) / 100);
}
