package core

import "strings"

// Importance — оценка важности сообщения 0..1.
func Importance(role, content string) float64 {
	if role == "system" || role == "tool" {
		return 0.9
	}
	s := 0.3
	if strings.Contains(content, "?") {
		s += 0.2
	}
	for _, kw := range []string{"error", "ошибк", "файл", "file", "путь",
		"path", "код", "code", "решени", "fix", "баг", "bug"} {
		if strings.Contains(strings.ToLower(content), kw) {
			s += 0.3
			break
		}
	}
	if len([]rune(content)) < 20 {
		s -= 0.2
	}
	if s < 0 {
		return 0
	}
	if s > 1 {
		return 1
	}
	return s
}
