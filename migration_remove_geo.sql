ALTER TABLE dealers DROP COLUMN IF EXISTS latitude;
ALTER TABLE dealers DROP COLUMN IF EXISTS longitude;
ALTER TABLE dealers DROP COLUMN IF EXISTS radius_meters;

ALTER TABLE attendance_logs DROP COLUMN IF EXISTS latitude;
ALTER TABLE attendance_logs DROP COLUMN IF EXISTS longitude;
ALTER TABLE attendance_logs DROP COLUMN IF EXISTS distance_from_dealer;
ALTER TABLE attendance_logs DROP COLUMN IF EXISTS location_overridden;

ALTER TABLE verification_logs DROP COLUMN IF EXISTS latitude;
ALTER TABLE verification_logs DROP COLUMN IF EXISTS longitude;

DROP TABLE IF EXISTS location_overrides;
