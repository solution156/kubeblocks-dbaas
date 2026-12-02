SELECT count(*) FILTER (WHERE stage = 'before'),
       count(*) FILTER (WHERE stage = 'after')
FROM dbaas_restore_drill
WHERE run_id = :'run_id';
