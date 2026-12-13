// Пакет core — ядро-утилиты: оценка токенов и компакт истории.
package core

// EstimateTokens — грубая оценка: ~4 символа на токен латиница,
// ~2 символа на токен кириллица/CJK.
func EstimateTokens(text string) int {
	cyr, other := 0, 0
	for _, r := range text {
		if r >= 0x0400 && r <= 0x04FF {
			cyr++
		} else {
			other++
		}
	}
	n := cyr/2 + other/4
	if cyr%2 != 0 || other%4 != 0 {
		n++
	}
	return n
}
