package bridge

import (
	"encoding/json"

	"github.com/faceup/faceup-tools/core"
	"github.com/faceup/faceup-tools/protocol"
)

// Core обрабатывает оценку токенов, компакт и резюме.
func Core(req protocol.Request) (protocol.Response, bool) {
	a := req.Args
	switch req.Tool {
	case "estimate_tokens":
		return protocol.Response{OK: true,
			Tokens: core.EstimateTokens(protocol.ArgString(a, "text"))}, true
	case "compact":
		msgs := protocol.ArgMessages(a, "messages")
		_, out := core.Compact(msgs,
			protocol.ArgInt(a, "keep_tail", 6),
			protocol.ArgInt(a, "summary_max", 4000))
		data, _ := json.Marshal(out)
		return protocol.Response{OK: true, Msgs: out,
			Output: string(data)}, true
	case "summarize":
		msgs := protocol.ArgMessages(a, "messages")
		keep := protocol.ArgInt(a, "keep_tail", 6)
		if len(msgs) <= keep {
			return protocol.Response{OK: true, Msg: ""}, true
		}
		text := core.Summarize(msgs[:len(msgs)-keep],
			protocol.ArgInt(a, "summary_max", 4000))
		return protocol.Response{OK: true, Msg: text}, true
	}
	return protocol.Response{}, false
}
