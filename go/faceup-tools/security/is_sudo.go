package security

import "strings"

// IsSudo — команда начинается с sudo (после пробелов).
func IsSudo(cmd string) bool {
	c := strings.TrimSpace(cmd)
	return c == "sudo" || strings.HasPrefix(c, "sudo ")
}
