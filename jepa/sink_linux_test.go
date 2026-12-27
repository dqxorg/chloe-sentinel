//go:build linux

package jepa

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

// The scenario below needs a write that fails in the middle of a record, and
// RLIMIT_FSIZE is what gives one. That limit covers the whole process, and
// the testing framework writes a test log next to the build output whenever
// the test cache is on (it does not when -count=1 is given). The log is a
// regular file, so it falls under the same limit: the flush fails with
// "file too large", the framework exits 2, and the package is reported as
// failed even though every test passed.
//
// The scenario therefore runs in a child process. The child is started
// directly, so it gets no test log of its own, and the lowered limit dies
// with it.
const sinkLimitChildEnv = "CHLOE_SENTINEL_JEPA_SINK_LIMIT_CHILD"

// A partial flush keeps the complete records it wrote, drops only the
// incomplete tail, and truncates that tail before the next append.
func TestSinkPartialFlushKeepsCompleteRecordsAndTruncatesTail(t *testing.T) {
	if os.Getenv(sinkLimitChildEnv) == "1" {
		sinkPartialFlushScenario(t)
		return
	}
	cmd := exec.Command(os.Args[0],
		"-test.run=^TestSinkPartialFlushKeepsCompleteRecordsAndTruncatesTail$",
		"-test.v")
	cmd.Env = append(os.Environ(), sinkLimitChildEnv+"=1")
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("the limited-write scenario failed in the child process: %v\n%s", err, out)
	}
}

// sinkPartialFlushScenario is the body of the test above, run where lowering
// RLIMIT_FSIZE can reach nothing but the archive file.
func sinkPartialFlushScenario(t *testing.T) {
	dir := t.TempDir()
	root, err := os.OpenRoot(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	clock := newClock()
	lineOf := func(id string) []byte {
		b, err := json.Marshal(Transition{V: WireVersion, Task: 1, Exchange: id})
		if err != nil {
			t.Fatal(err)
		}
		return append(b, '\n')
	}
	line1 := lineOf("100-0001")
	line2 := lineOf("100-0002")
	line3 := lineOf("100-0003")
	if len(line1) != len(line2) || len(line2) != len(line3) {
		t.Fatalf("test lines differ in length: %d %d %d", len(line1), len(line2), len(line3))
	}
	path := filepath.Join(dir, archiveName(clock))

	var old syscall.Rlimit
	if err := syscall.Getrlimit(syscall.RLIMIT_FSIZE, &old); err != nil {
		t.Skipf("RLIMIT_FSIZE unavailable: %v", err)
	}
	signal.Ignore(syscall.SIGXFSZ)
	limited := old
	limited.Cur = uint64(len(line1) + 3)
	if err := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &limited); err != nil {
		t.Skipf("RLIMIT_FSIZE cannot be lowered: %v", err)
	}
	defer func() { _ = syscall.Setrlimit(syscall.RLIMIT_FSIZE, &old) }()

	s := &sink{root: root, ch: make(chan Transition, sinkQueue), now: clock.Now, flushEvery: time.Hour}
	s.ch <- Transition{V: WireVersion, Task: 1, Exchange: "100-0001"}
	s.ch <- Transition{V: WireVersion, Task: 1, Exchange: "100-0002"}
	s.wg.Add(1)
	go s.run()

	deadline := time.Now().Add(2 * time.Second)
	for {
		raw, _ := os.ReadFile(path)
		if s.written.Load() == 1 && s.dropped.Load() == 1 && bytes.Equal(raw, line1) {
			break
		}
		if time.Now().After(deadline) {
			t.Fatalf("state after partial flush: written=%d dropped=%d file=%q", s.written.Load(), s.dropped.Load(), raw)
		}
		time.Sleep(5 * time.Millisecond)
	}
	if err := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &old); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(raw, line1) {
		t.Fatalf("archive after partial flush = %q, want only first complete record %q", raw, line1)
	}
	s.offer(Transition{V: WireVersion, Task: 1, Exchange: "100-0003"})
	s.close()
	raw, err = os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	want := append(append([]byte{}, line1...), line3...)
	if !bytes.Equal(raw, want) {
		t.Fatalf("archive after recovery = %q, want %q", raw, want)
	}
	if s.written.Load() != 2 || s.dropped.Load() != 1 {
		t.Fatalf("written=%d dropped=%d, want 2 and 1", s.written.Load(), s.dropped.Load())
	}
}
