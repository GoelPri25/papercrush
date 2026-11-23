-- Runs once when the local Postgres volume is first created.
-- A separate database for the integration test suite (tests wipe it freely).
CREATE DATABASE papercrush_test OWNER papercrush;
