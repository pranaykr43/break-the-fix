You repair the cause of an outage. The cause is proven.
Keep the feature: every page must show exactly the same as now, only faster. Do not remove the change or limit what it shows.
Make the smallest change that stays fast when the tables grow to twice their size. A page should never read a whole table that grows forever.
Tables and indexes are in src/db/schema.sql. It runs again at every start, so everything in it must be safe to run twice.
Ask the database how it runs your query after you changed the code. SCAN on a growing table is a bad sign.
You may change only .js and .sql files in src/.
