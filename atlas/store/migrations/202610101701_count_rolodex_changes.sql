-- How many times the Rolodex has changed, whoever changed it: every write to one of its tables
-- counts, through these triggers, so a writer can't forget to. `atlas serve` remembers the count
-- and tells the clients reading the Rolodex (rolodex.changed) when it moves, which is how it
-- notices the worker's reading, a process of its own. A read position counts when what the
-- reading line shows changes: a read starting, its first read done or begun again, a problem.

CREATE TABLE rolodex_changes (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    count INTEGER NOT NULL
);

INSERT INTO rolodex_changes (id, count) VALUES (1, 0);

CREATE TRIGGER companies_counted_on_insert AFTER INSERT ON companies BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER companies_counted_on_update AFTER UPDATE ON companies BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER companies_counted_on_delete AFTER DELETE ON companies BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER company_domains_counted_on_insert AFTER INSERT ON company_domains BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER company_domains_counted_on_update AFTER UPDATE ON company_domains BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER company_domains_counted_on_delete AFTER DELETE ON company_domains BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER people_counted_on_insert AFTER INSERT ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER people_counted_on_update AFTER UPDATE ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER people_counted_on_delete AFTER DELETE ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER handles_counted_on_insert AFTER INSERT ON handles BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER handles_counted_on_update AFTER UPDATE ON handles BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER handles_counted_on_delete AFTER DELETE ON handles BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER rep_aliases_counted_on_insert AFTER INSERT ON rep_aliases BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER rep_aliases_counted_on_update AFTER UPDATE ON rep_aliases BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER rep_aliases_counted_on_delete AFTER DELETE ON rep_aliases BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touches_counted_on_insert AFTER INSERT ON touches BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touches_counted_on_update AFTER UPDATE ON touches BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touches_counted_on_delete AFTER DELETE ON touches BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touch_people_counted_on_insert AFTER INSERT ON touch_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touch_people_counted_on_update AFTER UPDATE ON touch_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER touch_people_counted_on_delete AFTER DELETE ON touch_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deals_counted_on_insert AFTER INSERT ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deals_counted_on_update AFTER UPDATE ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deals_counted_on_delete AFTER DELETE ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deal_people_counted_on_insert AFTER INSERT ON deal_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deal_people_counted_on_update AFTER UPDATE ON deal_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deal_people_counted_on_delete AFTER DELETE ON deal_people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER commitments_counted_on_insert AFTER INSERT ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER commitments_counted_on_update AFTER UPDATE ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER commitments_counted_on_delete AFTER DELETE ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER facts_counted_on_insert AFTER INSERT ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER facts_counted_on_update AFTER UPDATE ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER facts_counted_on_delete AFTER DELETE ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER labels_counted_on_insert AFTER INSERT ON labels BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER labels_counted_on_update AFTER UPDATE ON labels BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER labels_counted_on_delete AFTER DELETE ON labels BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER merges_counted_on_insert AFTER INSERT ON merges BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER merges_counted_on_update AFTER UPDATE ON merges BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER merges_counted_on_delete AFTER DELETE ON merges BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_links_counted_on_insert AFTER INSERT ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_links_counted_on_update AFTER UPDATE ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_links_counted_on_delete AFTER DELETE ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER read_positions_counted_on_insert AFTER INSERT ON read_positions BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER read_positions_counted_on_update AFTER UPDATE OF first_read_done, problem ON read_positions BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER read_positions_counted_on_delete AFTER DELETE ON read_positions BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;
