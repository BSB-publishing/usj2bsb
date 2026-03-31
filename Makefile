PYTHON = python3

# Edition definitions
EDITIONS = bereanbible majoritybible

bereanbible_URL = https://bereanbible.com/bsb_tables.tsv
bereanbible_ID  = BSB

majoritybible_URL = https://majoritybible.com/msb_nt_tables.tsv
majoritybible_ID  = MSB

# New Testament book codes
NT_BOOKS = MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV

# Detect which editions have .usj content
ACTIVE_EDITIONS = $(foreach ed,$(EDITIONS),$(if $(wildcard content_usj/$(ed)/*.usj),$(ed)))

.PHONY: all help bereanbible majoritybible check-msb-content clean clean-cache

# Default target: run all editions that have content
all:
	@if [ -z "$(ACTIVE_EDITIONS)" ]; then \
		echo "No .usj files found in any content_usj/<edition>/ directory."; \
		echo "Run 'make help' for usage information."; \
		exit 1; \
	fi
	@$(foreach ed,$(ACTIVE_EDITIONS),$(MAKE) $(ed);)

help:
	@echo "Usage:"
	@echo "  make all            -- run pipeline for all editions that have content"
	@echo "  make bereanbible    -- download BSB source + convert + merge"
	@echo "  make majoritybible  -- download MSB source + convert + merge"
	@echo "  make clean          -- remove generated TSV files"
	@echo "  make clean-cache    -- remove cached source files (forces re-download)"
	@echo ""
	@echo "Place your .usj files in content_usj/bereanbible/ or content_usj/majoritybible/"
	@echo "before running the corresponding target."

# Check that majoritybible content contains only NT books
check-msb-content:
	@has_nt=0; has_ot=0; \
	for f in content_usj/majoritybible/*.usj; do \
		[ -f "$$f" ] || continue; \
		book=$$(basename "$$f" .usj); \
		is_nt=0; \
		for nt in $(NT_BOOKS); do \
			if [ "$$book" = "$$nt" ]; then is_nt=1; break; fi; \
		done; \
		if [ "$$is_nt" = "1" ]; then has_nt=1; \
		else has_ot=1; echo "WARNING: $$book.usj is an OT book -- ignored by majoritybible (NT only)"; \
		fi; \
	done; \
	if [ "$$has_nt" = "0" ]; then \
		echo "ERROR: No NT books found in content_usj/majoritybible/. The Majority Standard Bible covers the New Testament only."; \
		exit 1; \
	fi

# Per-edition cache: download source TSV
define EDITION_CACHE
cache/$(1)/source.tsv: | cache/$(1)
	@echo "Checking for updates from $$($(1)_URL)..."
	@if [ -f "$$@" ]; then \
		curl -s -z "$$@" -o "$$@.tmp" "$$($(1)_URL)"; \
		if [ -f "$$@.tmp" ]; then \
			echo "Remote file has been updated, using new version."; \
			mv "$$@.tmp" "$$@"; \
		else \
			echo "Using cached version (remote not modified)."; \
		fi \
	else \
		echo "Downloading $$($(1)_URL) for the first time..."; \
		curl -s -o "$$@" "$$($(1)_URL)"; \
		echo "Done."; \
	fi

cache/$(1):
	mkdir -p cache/$(1)
endef

$(foreach ed,$(EDITIONS),$(eval $(call EDITION_CACHE,$(ed))))

# Per-edition pipeline
define EDITION_RULES
$(1): output/$(1)/merged_full.tsv

output/$(1)/output.tsv: content_usj/$(1)/*.usj | output/$(1)
	$(PYTHON) usj2tsv.py content_usj/$(1)/ -o $$@

output/$(1)/merged.tsv: output/$(1)/output.tsv cache/$(1)/source.tsv
	$(PYTHON) merge_tsv.py $$< cache/$(1)/source.tsv -o $$@

output/$(1)/merged_fn.tsv: output/$(1)/merged.tsv cache/$(1)/source.tsv
	$(PYTHON) merge_footnotes_from_tsv.py $$< cache/$(1)/source.tsv -o $$@

output/$(1)/merged_full.tsv: output/$(1)/merged_fn.tsv cache/$(1)/source.tsv
	$(PYTHON) insert_missing_words_from_tsv.py $$< cache/$(1)/source.tsv -o $$@

output/$(1):
	mkdir -p output/$(1)
endef

$(foreach ed,$(EDITIONS),$(eval $(call EDITION_RULES,$(ed))))

# majoritybible must pass the NT-only check before anything runs
majoritybible: check-msb-content

clean:
	rm -rf output

clean-cache:
	$(foreach ed,$(EDITIONS),rm -f cache/$(ed)/source.tsv;)
