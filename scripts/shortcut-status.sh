#!/bin/sh
# Local, read-only input to macOS Shortcuts. Never include arbitrary catalog text.
set -eu
db="${AOS_DATA_DIR:-$HOME/Library/Application Support/AOS Photo}/app.db"
if [ ! -f "$db" ]; then
    printf '%s\n' '{"status":"no_library"}'
    exit 0
fi
# Ignore user sqlite startup commands. Do not accept SQL, a file selection or an
# action from Shortcuts. A saved job is not proof the engine is still running.
# A WAL database can require creation of its shared lock files. Use mode=rw
# (never create the database), then enforce query-only before reading tables.
cd "${db%/*}" || exit 1
if ! /usr/bin/sqlite3 -batch -bail -init /dev/null -cmd '.timeout 1500' 'file:app.db?mode=rw'  2>/dev/null <<'SQL'
PRAGMA trusted_schema=OFF;
PRAGMA query_only=ON;
WITH latest AS (
  SELECT kind, status, step, progress, updated_at, result_json FROM jobs
  WHERE kind IN ('import','edit','cull','export','relink')
  ORDER BY rowid DESC LIMIT 1
)
SELECT COALESCE((SELECT json_object(
  'task',kind,
  'status',CASE
    WHEN step='recovered' AND status='cancelled' THEN 'interrupted'
    WHEN kind='export' AND status='done' THEN CASE
      WHEN coalesce(json_valid(result_json),0)=0 THEN 'unknown'
      WHEN json_type(result_json)!='object' THEN 'unknown'
      WHEN json_type(result_json,'$.remaining')!='array' OR
           json_type(result_json,'$.skipped')!='array' OR
           json_type(result_json,'$.cancelled') NOT IN ('true','false') OR
           json_type(result_json,'$.low_space') NOT IN ('true','false') THEN 'unknown'
      WHEN json_array_length(result_json,'$.remaining')>0 THEN 'unfinished'
      WHEN json_extract(result_json,'$.cancelled')=1 THEN 'cancelled'
      WHEN json_array_length(result_json,'$.skipped')>0 OR
           json_extract(result_json,'$.low_space')=1 THEN 'incomplete'
      WHEN json_type(result_json,'$.gallery_error')='text' THEN 'incomplete'
      WHEN json_type(result_json,'$.gallery_error') IS NOT NULL AND
           json_type(result_json,'$.gallery_error')!='null' THEN 'unknown'
      -- Work units count frame/preset pairs. An extra XMP may raise the file count.
      WHEN (json_type(result_json,'$.completed') IS NOT NULL OR json_type(result_json,'$.total') IS NOT NULL)
           AND (json_type(result_json,'$.completed') IS NOT 'integer' OR
                json_type(result_json,'$.total') IS NOT 'integer' OR
                json_extract(result_json,'$.total')<=0 OR
                json_extract(result_json,'$.completed')>json_extract(result_json,'$.total') OR
                json_extract(result_json,'$.completed')<0) THEN 'unknown'
      WHEN json_extract(result_json,'$.completed')<json_extract(result_json,'$.total') THEN 'unfinished'
      WHEN json_type(result_json,'$.files') IS NOT 'array' OR
           json_array_length(result_json,'$.files')=0 OR
           json_extract(result_json,'$.total')>json_array_length(result_json,'$.files') OR
           EXISTS (SELECT 1 FROM json_each(result_json,'$.files') WHERE type!='text' OR trim(value)='') OR
           (SELECT count(DISTINCT value) FROM json_each(result_json,'$.files'))!=json_array_length(result_json,'$.files')
           THEN 'unknown'
      WHEN EXISTS (SELECT 1 FROM json_each(result_json)
                   WHERE key IN ('count','file_count') AND
                     (type!='integer' OR value!=json_array_length(result_json,'$.files'))) THEN 'unknown'
      -- Older exports may have neither list. A modern receipt requires both.
      WHEN (json_type(result_json,'$.sizes') IS NOT NULL OR json_type(result_json,'$.identities') IS NOT NULL)
           AND (json_type(result_json,'$.sizes') IS NOT 'array' OR
                json_type(result_json,'$.identities') IS NOT 'array' OR
                json_array_length(result_json,'$.sizes')!=json_array_length(result_json,'$.files') OR
                json_array_length(result_json,'$.identities')!=json_array_length(result_json,'$.files') OR
                EXISTS (SELECT 1 FROM json_each(result_json,'$.sizes') WHERE type!='integer' OR value<=0) OR
                EXISTS (SELECT 1 FROM json_each(result_json,'$.identities')
                        WHERE CASE WHEN type!='array' THEN 1 ELSE json_array_length(value)!=3 OR
                            json_type(value,'$[0]') IS NOT 'integer' OR json_type(value,'$[1]') IS NOT 'integer' OR
                            json_type(value,'$[2]') IS NOT 'integer' END)) THEN 'unknown'
      WHEN EXISTS (SELECT 1 FROM json_each(result_json,'$.identities')
                   GROUP BY json_extract(value,'$[0]'),json_extract(value,'$[1]') HAVING count(*)>1)
           THEN 'unknown'
      ELSE 'done' END
    WHEN status IN ('running','error','cancelled','done') THEN status
    ELSE 'unknown' END,
  'percent',max(0,min(100,CAST(round(100*coalesce(progress,0)) AS INTEGER))),
  'age_seconds',max(0,unixepoch()-unixepoch(updated_at))
) FROM latest), '{"status":"no_jobs"}');
SQL
then
    printf '%s\n' '{"status":"unavailable"}'
fi
