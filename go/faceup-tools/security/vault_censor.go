package security

import (
	"sort"
	"strings"
)

// Censor заменяет реальные ключи маркерами [KEY:id] во всем тексте,
// который уходит модели (включая результаты тулов и историю).
func Censor(text string) string {
	keys := make([]string, 0, len(vaultRev))
	for real := range vaultRev {
		keys = append(keys, real)
	}
	sort.Slice(keys, func(i, j int) bool { return len(keys[i]) > len(keys[j]) })
	for _, real := range keys {
		text = strings.ReplaceAll(text, real, "[KEY:"+vaultRev[real]+"]")
	}
	return text
}
