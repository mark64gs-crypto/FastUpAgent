package security

// Approve решает, можно ли выполнить команду без системного запроса.
// true — выполнять; false — спросить пользователя (модалку рисует TUI).
//
// risk  — всё сразу;
// fast  — всё сразу, кроме sudo;
// safe  — каждая команда через пользователя.
func Approve(mode, cmd string) bool {
	switch mode {
	case "risk":
		return true
	case "fast":
		return !IsSudo(cmd)
	default:
		return false
	}
}
