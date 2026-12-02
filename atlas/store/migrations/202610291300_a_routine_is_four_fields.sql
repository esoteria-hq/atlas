-- A routine is four fields: name, instruction, trigger and end date
-- (.scratch/routines-rework/issues/04-routine-is-four-fields.md). The trigger is saved whole in
-- trigger_json (a schedule with the pages and feeds it watches, a one-off time, or an app event),
-- the end date in ends_at. Expand only: requirements_json, monitoring_json, workflow_json,
-- delivery and deliver_at stay for the release before, which still reads them, and are dropped
-- once no kept release does. An event trigger is also written to requirements_json in the shape
-- that release reads (`routines.save`), which keeps the table's CHECK letting an event routine
-- with no next run stay on. The instruction those settings are written into goes in a column of
-- its own, converted_instruction, which a routine runs by until it is next saved (`routines.save`
-- clears it); instruction stays as the release before wrote it, and routine_proposals as it is.
ALTER TABLE routines ADD COLUMN trigger_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE routines ADD COLUMN ends_at REAL;
ALTER TABLE routines ADD COLUMN converted_instruction TEXT;

-- The trigger: a schedule (with the page, feed or Hacker News story or topic its monitoring
-- watched), else the first app event it started on (a custom webhook, a Linear team's issues or
-- an event selector), else a one-off at its next run or, once run, its last run.
UPDATE routines SET trigger_json = CASE
    WHEN id IN ('brief:morning','brief:pre','brief:post') THEN '{}'
    WHEN schedule IS NOT NULL THEN json_object(
        'kind', 'schedule',
        'cron', schedule,
        'timezone', CASE WHEN follows_rep THEN NULL ELSE timezone END,
        'watches', json(CASE
            WHEN json_extract(monitoring_json,'$.url') IS NOT NULL
                THEN json_array(json_object('kind','page','url',
                    json_extract(monitoring_json,'$.url')))
            WHEN json_extract(monitoring_json,'$.feed_id') IS NOT NULL
                THEN json_array(json_object('kind','feed','feed_id',
                    json_extract(monitoring_json,'$.feed_id')))
            WHEN json_extract(monitoring_json,'$.hacker_news') IS NOT NULL
                THEN json_array(json_object(
                    'kind','hacker_news',
                    'story_or_topic', json_extract(monitoring_json,'$.hacker_news.kind'),
                    'value', json_extract(monitoring_json,'$.hacker_news.value'),
                    'lookback_seconds',
                        COALESCE(json_extract(monitoring_json,'$.hacker_news.lookback_seconds'),
                            86400),
                    'limit', COALESCE(json_extract(monitoring_json,'$.hacker_news.limit'), 30)))
            ELSE '[]' END),
        'research_poll_seconds',
            COALESCE(json_extract(requirements_json,'$.research_poll_seconds'), 900))
    WHEN requirements_json LIKE '%custom.webhook%'
        THEN json_object('kind','event','source','custom.webhook')
    WHEN requirements_json LIKE '%"linear.issue:%' THEN (
        SELECT json_object(
            'kind', 'event',
            'source', 'linear.issue',
            'connection_id', (
                SELECT c.value FROM json_each(requirements_json,'$.connection_ids') c
                JOIN connections k ON k.id=c.value WHERE k.provider='linear' LIMIT 1),
            'resource', substr(s.value, 14, 36),
            'event_kinds', json('["' || replace(substr(s.value, 51), ',', '","') || '"]'))
        FROM json_each(requirements_json,'$.sources') s
        WHERE s.value LIKE 'linear.issue:%' LIMIT 1)
    WHEN json_array_length(json_extract(requirements_json,'$.event_selectors'))>0
        THEN json_object(
            'kind', 'event',
            'source', json_extract(requirements_json,'$.event_selectors[0].source'),
            'connection_id', json_extract(requirements_json,'$.event_selectors[0].connection_id'),
            'resource', json_extract(requirements_json,'$.event_selectors[0].resource'),
            'event_kinds', json(COALESCE(
                json_extract(requirements_json,'$.event_selectors[0].event_kinds'), '[]')))
    ELSE json_object(
        'kind', 'once',
        'at', COALESCE(next_at,
            (SELECT max(scheduled_at) FROM routine_runs r WHERE r.routine_id=routines.id),
            created_at),
        'timezone', CASE WHEN follows_rep THEN NULL ELSE timezone END)
END;

-- The end date of a routine Atlas made is its goal's deadline.
UPDATE routines SET ends_at = (SELECT a.until_at FROM routine_automation a WHERE a.routine_id=routines.id);

-- What the removed settings carried that a run still needs goes into the converted instruction,
-- whole, as the routine block used to say it: a recipe's fresh inputs and format, what a watch reports, a
-- reminder that always shows, an update check that stays quiet when nothing is new, the goal's
-- finish, the news, LinkedIn and research reads and feeds it was set up for, and the sources and
-- actions it named. Tools, accounts, Mac connectors and the cloud computer were where to look,
-- which a run finds for itself.
UPDATE routines SET converted_instruction = instruction
    || CASE WHEN json_extract(workflow_json,'$.fresh_inputs') IS NOT NULL
        THEN char(10) || 'Each run, gather fresh: ' || json_extract(workflow_json,'$.fresh_inputs')
            || char(10) || 'Present it as: ' || json_extract(workflow_json,'$.output_format')
        ELSE '' END
    || CASE WHEN json_extract(monitoring_json,'$.attention') IS NOT NULL
        THEN char(10) || 'Report only changes that match: '
            || json_extract(monitoring_json,'$.attention')
            || ' When nothing that matches changed, finish quietly.'
        ELSE '' END
    || CASE
        WHEN delivery='reminder' THEN char(10) || 'Always remind the user when this runs.'
        WHEN delivery='updates' AND json_extract(monitoring_json,'$.attention') IS NULL
            THEN char(10) || 'Report only verified findings worth the user''s attention; when '
                || 'nothing is new, finish quietly.'
        ELSE '' END
    || COALESCE((SELECT char(10) || 'Finished when: ' || a.completion_condition
        FROM routine_automation a
        WHERE a.routine_id=routines.id AND a.completion_condition<>''), '')
    || CASE WHEN json_extract(requirements_json,'$.news.query') IS NOT NULL
        THEN char(10) || 'News search: "' || json_extract(requirements_json,'$.news.query')
            || '", past ' || COALESCE(json_extract(requirements_json,'$.news.time_range'), 'day')
            || '.'
        ELSE '' END
    || COALESCE((SELECT char(10) || 'Public LinkedIn reads: '
            || group_concat(json_extract(l.value,'$.tool') || ' '
                || json_extract(l.value,'$.slug'), ', ') || '.'
        FROM json_each(requirements_json,'$.linkedin_public') l), '')
    || COALESCE((SELECT char(10) || 'Research reads: '
            || group_concat(json_extract(t.value,'$.tool') || ' '
                || json_extract(t.value,'$.arguments'), '; ') || '.'
        FROM json_each(requirements_json,'$.research_targets') t), '')
    || COALESCE((SELECT char(10) || 'Feeds to read: ' || group_concat(f.url, ', ') || '.'
        FROM json_each(requirements_json,'$.feed_ids') i JOIN public_feeds f ON f.id=i.value
        WHERE i.value IS NOT json_extract(monitoring_json,'$.feed_id')), '')
    || COALESCE((SELECT char(10) || 'Sources it reads: ' || group_concat(s.value, ', ') || '.'
        FROM json_each(requirements_json,'$.sources') s
        WHERE s.value NOT LIKE 'linear.issue:%' AND s.value<>'custom.webhook'), '')
    || COALESCE((SELECT char(10) || 'What it does: ' || group_concat(a.value, '; ') || '.'
        FROM json_each(requirements_json,'$.actions') a), '')
WHERE id NOT IN ('brief:morning','brief:pre','brief:post');
