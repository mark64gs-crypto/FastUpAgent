// Пакет tools — нативные тулы Go: время и терминал.
package tools

import (
	"fmt"
	"time"
)

// Time возвращает текущее время: короткий summary и развёрнутый output.
func Time(format, tz string) (string, string) {
	now := time.Now()
	if tz != "" {
		if loc, err := time.LoadLocation(tz); err == nil {
			now = now.In(loc)
		}
	}
	if format == "" {
		format = time.RFC3339
	}
	return now.Format(format), fmt.Sprintf(
		"%s\nunix=%d\nweekday=%s\ntz=%s",
		now.Format(format), now.Unix(), now.Weekday(), now.Location())
}
