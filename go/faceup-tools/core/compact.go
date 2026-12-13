package core

import "github.com/faceup/faceup-tools/protocol"

// Compact заменяет историю на [резюме] + хвост последних сообщений.
// Возвращает текст резюме и новую историю (для сохранения метаданных
// Python использует только текст резюме).
func Compact(msgs []protocol.Msg, keepTail, summaryMax int) (string, []protocol.Msg) {
	if len(msgs) <= keepTail {
		return "", msgs
	}
	head, tail := msgs[:len(msgs)-keepTail], msgs[len(msgs)-keepTail:]
	summary := "[СЖАТАЯ ИСТОРИЯ — резюме]\n" + Summarize(head, summaryMax) +
		"\n[Полная история сохранена; детали восстанавливаются из хранилища]"
	out := append([]protocol.Msg{{Role: "system", Content: summary}}, tail...)
	return summary, out
}
