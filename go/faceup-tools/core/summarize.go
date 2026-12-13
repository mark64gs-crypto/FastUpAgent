package core

import (
	"encoding/json"
	"strings"

	"github.com/faceup/faceup-tools/protocol"
)

// Summarize строит структурированное резюме по "голове" истории:
// запросы пользователя, ключевые решения, суть tool-результатов.
func Summarize(head []protocol.Msg, maxChars int) string {
	var asks, decisions, results []string
	for _, m := range head {
		switch m.Role {
		case "user":
			asks = append(asks, Cut(m.Content, 200))
		case "assistant":
			if Importance(m.Role, m.Content) >= 0.6 {
				decisions = append(decisions, Cut(m.Content, 200))
			}
		case "tool":
			essence := m.Content
			if strings.HasPrefix(strings.TrimSpace(essence), "{") {
				var d map[string]any
				if json.Unmarshal([]byte(essence), &d) == nil {
					if s, ok := d["summary"].(string); ok {
						essence = s
					}
				}
			}
			results = append(results, Cut(essence, 200))
		}
	}
	var b strings.Builder
	if len(asks) > 0 {
		b.WriteString("## Запросы пользователя\n")
		for _, s := range Last(asks, 10) {
			b.WriteString("- " + s + "\n")
		}
	}
	if len(decisions) > 0 {
		b.WriteString("## Ключевые решения\n")
		for _, s := range Last(decisions, 10) {
			b.WriteString("- " + s + "\n")
		}
	}
	if len(results) > 0 {
		b.WriteString("## Результаты инструментов (суть)\n")
		for _, s := range Last(results, 10) {
			b.WriteString("- " + s + "\n")
		}
	}
	text := b.String()
	if len([]rune(text)) > maxChars {
		text = string([]rune(text)[:maxChars])
	}
	return text
}
