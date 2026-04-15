ALTER TABLE public.users 
ADD COLUMN IF NOT EXISTS current_listing_id text,
ADD COLUMN IF NOT EXISTS images_count integer DEFAULT 0,
ADD COLUMN IF NOT EXISTS accumulated_text text,
ADD COLUMN IF NOT EXISTS hooks jsonb;
