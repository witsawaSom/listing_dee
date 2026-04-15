ALTER TABLE public.listings 
ADD COLUMN IF NOT EXISTS near_arl text,
ADD COLUMN IF NOT EXISTS meter_bts integer,
ADD COLUMN IF NOT EXISTS meter_mrt integer,
ADD COLUMN IF NOT EXISTS meter_arl integer,
ADD COLUMN IF NOT EXISTS meter_learning integer,
ADD COLUMN IF NOT EXISTS new boolean;
