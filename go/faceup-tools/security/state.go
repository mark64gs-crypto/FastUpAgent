// Пакет security — safe-key и sudo-гейт. Состояние хранилища живёт здесь,
// а не в main.go: вызывающий только передаёт текст/команду.
package security

var (
	vaultReal = map[string]string{}
	vaultRev  = map[string]string{}
)
