ALTER TABLE public.listings 
ADD COLUMN IF NOT EXISTS status text,
ADD COLUMN IF NOT EXISTS floor_info text,
ADD COLUMN IF NOT EXISTS near_bts text,
ADD COLUMN IF NOT EXISTS distance_bts text,
ADD COLUMN IF NOT EXISTS near_mrt text,
ADD COLUMN IF NOT EXISTS distance_mrt text,
ADD COLUMN IF NOT EXISTS near_apl text,
ADD COLUMN IF NOT EXISTS distance_apl text,
ADD COLUMN IF NOT EXISTS pet boolean DEFAULT false,
ADD COLUMN IF NOT EXISTS learning text,
ADD COLUMN IF NOT EXISTS distance_learning text;
