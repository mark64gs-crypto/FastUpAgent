package bridge

import "github.com/faceup/faceup-tools/protocol"

// Dispatch — единая точка маршрутизации: безопасность, ядро, тулы.
func Dispatch(req protocol.Request) protocol.Response {
	if r, ok := Security(req); ok {
		return r
	}
	if r, ok := Core(req); ok {
		return r
	}
	if r, ok := Tools(req); ok {
		return r
	}
	return protocol.Response{OK: false,
		Error:   "unknown tool: " + req.Tool,
		Summary: "unknown tool: " + req.Tool}
}
