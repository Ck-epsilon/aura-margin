-- 012：段落审校状态。导出可以只带已审的段落。

ALTER TABLE segments ADD COLUMN reviewed INTEGER NOT NULL DEFAULT 0;
