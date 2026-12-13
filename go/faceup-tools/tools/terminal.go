package tools

import (
	"os/exec"
)

const MaxOutput = 4000

// Terminal выполняет команду через sh -c, ограничивает вывод,
// ошибки (stderr) не скрывает — они попадают в output.
func Terminal(cmd string) (bool, string, string) {
	if cmd == "" {
		return false, "empty command", ""
	}
	out, err := exec.Command("sh", "-c", cmd).CombinedOutput()
	text := string(out)
	truncated := false
	if len(text) > MaxOutput {
		text = text[:MaxOutput]
		truncated = true
	}
	summary := "ok"
	if err != nil {
		summary = "error: " + err.Error()
	}
	if truncated {
		summary += " (truncated)"
	}
	return err == nil, summary, text
}
