-- Drop unused columns from listings table
-- Run this in Supabase SQL Editor AFTER verifying the LINE bot flow works end-to-end
-- WARNING: This is irreversible. Make sure you have a backup first.

ALTER TABLE public.listings
  DROP COLUMN IF EXISTS status,
  DROP COLUMN IF EXISTS distance_bts,
  DROP COLUMN IF EXISTS distance_mrt,
  DROP COLUMN IF EXISTS distance_apl,
  DROP COLUMN IF EXISTS near_apl,
  DROP COLUMN IF EXISTS contact_phone,
  DROP COLUMN IF EXISTS contact_line,
  DROP COLUMN IF EXISTS contact_info,
  DROP COLUMN IF EXISTS facilities,
  DROP COLUMN IF EXISTS highlights,
  DROP COLUMN IF EXISTS pet_friendly,
  DROP COLUMN IF EXISTS selected_hooks,
  DROP COLUMN IF EXISTS media_files,
  DROP COLUMN IF EXISTS current_trend,
  DROP COLUMN IF EXISTS render_status,
  DROP COLUMN IF EXISTS render_id,
  DROP COLUMN IF EXISTS video_url,
  DROP COLUMN IF EXISTS video_path;
