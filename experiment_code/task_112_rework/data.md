<!--
12-13-2026

Goal of TASK-112 is to make it more efficient to programmatically add items.

Current approach is to create bulk update methods so that we don't have to call kb.update_state() after writing each item.

Example of success would be if `docs_for_productivity::build_week.py` ran in under 5 seconds, rather than the current ~20 seconds

ONe appraoch may involve providing an improved Markdown writing interface so that we only need to worry about what file a candidate Item should be written to and what content will be written.
- perhaps there is a way to write content with the mistletoe library?

-->
# ABC-1 Yo
This is a markdown document with a data block in it.

```yaml (data)
field1: yo
field2: 27
```
See ya later.