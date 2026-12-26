package enrich

import (
	"os"
	"testing"

	"github.com/dqxorg/chloe-sentinel/db"
)

func TestMain(m *testing.M) {
	db.SuffixTestDatabase("enrich")
	os.Exit(m.Run())
}
