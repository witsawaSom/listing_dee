-- Add local_path and is_best columns to images table
-- for batch Vision AI analysis and best image tracking

ALTER TABLE images ADD COLUMN IF NOT EXISTS local_path TEXT DEFAULT '';
ALTER TABLE images ADD COLUMN IF NOT EXISTS is_best BOOLEAN DEFAULT FALSE;
