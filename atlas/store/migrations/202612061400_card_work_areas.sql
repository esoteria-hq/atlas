-- The work area a card's own rules give it when it is made, set once
-- (`chat_lifecycles.CARD_WORK_AREAS`): one chat can hold cards of several areas. NULL when its
-- rules give none, and for every card made before this, which read their chat's area instead.
ALTER TABLE approvals ADD COLUMN area TEXT
    CHECK (area IN ('make', 'sales', 'marketing', 'finance', 'operations'));
