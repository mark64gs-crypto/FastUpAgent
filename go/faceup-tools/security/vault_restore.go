package security

import "regexp"

var keyMarker = regexp.MustCompile(`\[KEY:([a-zA-Z0-9_-]+)\]`)

// Restore подставляет реальные ключи вместо маркеров только в аргументах
// исходящих тулов. Неизвестные маркеры остаются как есть.
func Restore(text string) string {
	return keyMarker.ReplaceAllStringFunc(text, func(match string) string {
		id := keyMarker.FindStringSubmatch(match)[1]
		if real, ok := vaultReal[id]; ok {
			return real
		}
		return match
	})
}
