// FaceUpHarness — точка входа Go-ядра.
//
// Только чтение JSON-строк из stdin и запись ответов в stdout.
// Вся логика разложена по пакетам: protocol, security, core, tools, bridge.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"

	"github.com/faceup/faceup-tools/bridge"
	"github.com/faceup/faceup-tools/protocol"
)

func main() {
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 0, 64*1024), 4*1024*1024)
	w := bufio.NewWriter(os.Stdout)
	for scanner.Scan() {
		var req protocol.Request
		if err := json.Unmarshal(scanner.Bytes(), &req); err != nil {
			continue // битая строка не роняет мост
		}
		resp := bridge.Dispatch(req)
		resp.ID = req.ID
		data, _ := json.Marshal(resp)
		fmt.Fprintln(w, string(data))
		_ = w.Flush()
	}
}
