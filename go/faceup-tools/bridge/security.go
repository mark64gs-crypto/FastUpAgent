// Пакет bridge — маршрутизация запросов по подсистемам.
package bridge

import (
	"github.com/faceup/faceup-tools/protocol"
	"github.com/faceup/faceup-tools/security"
)

// Security обрабатывает safe-key и sudo; ok=false — тул не наш.
func Security(req protocol.Request) (protocol.Response, bool) {
	a := req.Args
	switch req.Tool {
	case "vault_load":
		return protocol.Response{OK: true,
			IDs: security.Load(protocol.ArgString(a, "path"))}, true
	case "vault_censor":
		return protocol.Response{OK: true,
			Text: security.Censor(protocol.ArgString(a, "text"))}, true
	case "vault_restore":
		return protocol.Response{OK: true,
			Text: security.Restore(protocol.ArgString(a, "text"))}, true
	case "sudo_approve":
		yes := security.Approve(protocol.ArgString(a, "mode"),
			protocol.ArgString(a, "cmd"))
		return protocol.Response{OK: yes, Approved: yes}, true
	}
	return protocol.Response{}, false
}
