package protocol

import "encoding/json"

// ArgString — строковый аргумент запроса; пустая строка, если его нет.
func ArgString(a map[string]json.RawMessage, key string) string {
	var s string
	if raw, ok := a[key]; ok {
		_ = json.Unmarshal(raw, &s)
	}
	return s
}

// ArgInt — целый аргумент; def, если аргумента нет или он битый.
func ArgInt(a map[string]json.RawMessage, key string, def int) int {
	var n int
	if raw, ok := a[key]; ok {
		if json.Unmarshal(raw, &n) == nil {
			return n
		}
	}
	return def
}

// ArgMessages — массив сообщений истории.
func ArgMessages(a map[string]json.RawMessage, key string) []Msg {
	var msgs []Msg
	if raw, ok := a[key]; ok {
		_ = json.Unmarshal(raw, &msgs)
	}
	return msgs
}
