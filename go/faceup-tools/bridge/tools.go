package bridge

import (
	"github.com/faceup/faceup-tools/protocol"
	"github.com/faceup/faceup-tools/tools"
)

// Tools обрабатывает нативные тулы Go.
func Tools(req protocol.Request) (protocol.Response, bool) {
	a := req.Args
	switch req.Tool {
	case "terminal", "shell":
		ok, summary, output := tools.Terminal(protocol.ArgString(a, "cmd"))
		return protocol.Response{OK: ok, Summary: summary,
			Output: output}, true
	case "time":
		summary, output := tools.Time(protocol.ArgString(a, "format"),
			protocol.ArgString(a, "tz"))
		return protocol.Response{OK: true, Summary: summary,
			Output: output}, true
	}
	return protocol.Response{}, false
}
