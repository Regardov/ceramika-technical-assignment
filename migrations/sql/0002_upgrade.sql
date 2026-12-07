CREATE FUNCTION check_no_active_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'active' THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_create_draft';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER no_active_insert
BEFORE INSERT ON recipes
FOR EACH ROW EXECUTE FUNCTION check_no_active_insert();

CREATE FUNCTION check_recipe_total() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'active'
        AND (
            SELECT COALESCE(SUM(basis_points), 0)
            FROM recipe_items
            WHERE recipe_id = NEW.id
        ) <> 10000 THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_total';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER recipe_total
BEFORE UPDATE OF status ON recipes
FOR EACH ROW EXECUTE FUNCTION check_recipe_total();

CREATE FUNCTION check_recipe_item_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM recipes WHERE id = NEW.recipe_id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM recipes
        WHERE id = NEW.recipe_id
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER recipe_item_insert
BEFORE INSERT ON recipe_items
FOR EACH ROW EXECUTE FUNCTION check_recipe_item_insert();

CREATE FUNCTION check_recipe_item_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM recipes WHERE id IN (OLD.recipe_id, NEW.recipe_id) ORDER BY id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM recipes
        WHERE id IN (OLD.recipe_id, NEW.recipe_id)
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER recipe_item_update
BEFORE UPDATE ON recipe_items
FOR EACH ROW EXECUTE FUNCTION check_recipe_item_update();

CREATE FUNCTION check_recipe_item_delete() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM recipes WHERE id = OLD.recipe_id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM recipes
        WHERE id = OLD.recipe_id
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_locked';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER recipe_item_delete
BEFORE DELETE ON recipe_items
FOR EACH ROW EXECUTE FUNCTION check_recipe_item_delete();

CREATE FUNCTION check_recipe_status_locked() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.status = 'active' AND NEW.status NOT IN ('active', 'archived'))
        OR (OLD.status = 'archived' AND NEW.status <> 'archived')
        OR (
            OLD.status IN ('active', 'archived')
            AND (NEW.product_id <> OLD.product_id OR NEW.kind <> OLD.kind OR NEW.version <> OLD.version)
        ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'recipe_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER recipe_status_locked
BEFORE UPDATE ON recipes
FOR EACH ROW EXECUTE FUNCTION check_recipe_status_locked();

CREATE FUNCTION check_card_approve_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'active' THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_create_draft';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_approve_insert
BEFORE INSERT ON tech_cards
FOR EACH ROW EXECUTE FUNCTION check_card_approve_insert();

CREATE FUNCTION check_card_approve_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'active'
    AND NOT EXISTS (
        SELECT 1
        FROM card_steps
        WHERE card_id = NEW.id
            AND required = 1
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_required_step';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_approve_update
BEFORE UPDATE ON tech_cards
FOR EACH ROW EXECUTE FUNCTION check_card_approve_update();

CREATE FUNCTION check_card_locked() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.status = 'active' AND NEW.status NOT IN ('active', 'archived'))
        OR (OLD.status = 'archived' AND NEW.status <> 'archived')
        OR (
            OLD.status IN ('active', 'archived')
            AND (NEW.product_id <> OLD.product_id OR NEW.version <> OLD.version OR NEW.name <> OLD.name)
        ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_locked
BEFORE UPDATE ON tech_cards
FOR EACH ROW EXECUTE FUNCTION check_card_locked();

CREATE FUNCTION check_card_step_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards WHERE id = NEW.card_id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM tech_cards
        WHERE id = NEW.card_id
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_step_insert
BEFORE INSERT ON card_steps
FOR EACH ROW EXECUTE FUNCTION check_card_step_insert();

CREATE FUNCTION check_card_step_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards WHERE id IN (OLD.card_id, NEW.card_id) ORDER BY id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM tech_cards
        WHERE id IN (OLD.card_id, NEW.card_id)
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_step_update
BEFORE UPDATE ON card_steps
FOR EACH ROW EXECUTE FUNCTION check_card_step_update();

CREATE FUNCTION check_card_step_delete() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards WHERE id = OLD.card_id FOR UPDATE;
    IF EXISTS (
        SELECT 1
        FROM tech_cards
        WHERE id = OLD.card_id
            AND status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER card_step_delete
BEFORE DELETE ON card_steps
FOR EACH ROW EXECUTE FUNCTION check_card_step_delete();

CREATE FUNCTION check_card_param_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards c JOIN card_steps s ON s.card_id = c.id WHERE s.id = NEW.step_id FOR UPDATE OF c, s;
    IF EXISTS (
        SELECT 1
        FROM card_steps s
        JOIN tech_cards c ON c.id = s.card_id
        WHERE s.id = NEW.step_id
            AND c.status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_param_insert
BEFORE INSERT ON step_parameters
FOR EACH ROW EXECUTE FUNCTION check_card_param_insert();

CREATE FUNCTION check_card_param_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards c JOIN card_steps s ON s.card_id = c.id WHERE s.id IN (OLD.step_id, NEW.step_id) ORDER BY c.id, s.id FOR UPDATE OF c, s;
    IF EXISTS (
        SELECT 1
        FROM card_steps s
        JOIN tech_cards c ON c.id = s.card_id
        WHERE s.id IN (OLD.step_id, NEW.step_id)
            AND c.status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER card_param_update
BEFORE UPDATE ON step_parameters
FOR EACH ROW EXECUTE FUNCTION check_card_param_update();

CREATE FUNCTION check_card_param_delete() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM tech_cards c JOIN card_steps s ON s.card_id = c.id WHERE s.id = OLD.step_id FOR UPDATE OF c, s;
    IF EXISTS (
        SELECT 1
        FROM card_steps s
        JOIN tech_cards c ON c.id = s.card_id
        WHERE s.id = OLD.step_id
            AND c.status IN ('active', 'archived')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'card_locked';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER card_param_delete
BEFORE DELETE ON step_parameters
FOR EACH ROW EXECUTE FUNCTION check_card_param_delete();

CREATE FUNCTION check_batch_norms() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM orders WHERE id = NEW.order_id FOR SHARE;
    PERFORM 1 FROM recipes WHERE id IN (NEW.mass_recipe_id, NEW.glaze_recipe_id) ORDER BY id FOR SHARE;
    PERFORM 1 FROM tech_cards WHERE id = NEW.card_id FOR SHARE;
    IF NOT EXISTS (
        SELECT 1
        FROM orders o
        JOIN recipes m ON m.id = NEW.mass_recipe_id
        JOIN recipes g ON g.id = NEW.glaze_recipe_id
        JOIN tech_cards t ON t.id = NEW.card_id
        WHERE o.id = NEW.order_id
            AND m.kind = 'mass'
            AND g.kind = 'glaze'
            AND m.product_id = o.product_id
            AND g.product_id = o.product_id
            AND t.product_id = o.product_id
            AND m.status = 'active'
            AND g.status = 'active'
            AND t.status = 'active'
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'batch_norms';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER batch_norms
BEFORE INSERT ON batches
FOR EACH ROW EXECUTE FUNCTION check_batch_norms();

CREATE FUNCTION check_batch_norms_locked() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.order_id <> OLD.order_id
    OR NEW.mass_recipe_id <> OLD.mass_recipe_id
    OR NEW.glaze_recipe_id <> OLD.glaze_recipe_id
    OR NEW.card_id <> OLD.card_id THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'batch_norms';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER batch_norms_locked
BEFORE UPDATE ON batches
FOR EACH ROW EXECUTE FUNCTION check_batch_norms_locked();

CREATE FUNCTION check_order_product_locked() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.product_id <> OLD.product_id
    AND EXISTS (
        SELECT 1
        FROM batches
        WHERE order_id = OLD.id
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'batch_norms';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER order_product_locked
BEFORE UPDATE OF product_id ON orders
FOR EACH ROW EXECUTE FUNCTION check_order_product_locked();

CREATE FUNCTION check_raw_use_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM raw_lots WHERE id = NEW.raw_lot_id FOR SHARE;
    IF EXISTS (
        SELECT 1
        FROM raw_lots
        WHERE id = NEW.raw_lot_id
            AND status = 'blocked'
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'raw_blocked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER raw_use_insert
BEFORE INSERT ON batch_raw
FOR EACH ROW EXECUTE FUNCTION check_raw_use_insert();

CREATE FUNCTION check_raw_use_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM raw_lots WHERE id = NEW.raw_lot_id FOR SHARE;
    IF EXISTS (
        SELECT 1
        FROM raw_lots
        WHERE id = NEW.raw_lot_id
            AND status = 'blocked'
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'raw_blocked';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER raw_use_update
BEFORE UPDATE ON batch_raw
FOR EACH ROW EXECUTE FUNCTION check_raw_use_update();

CREATE FUNCTION check_batch_closed_insert() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'completed'
    AND EXISTS (
        SELECT 1
        FROM card_steps
        WHERE card_id = NEW.card_id
            AND required = 1
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'steps_pending';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER batch_closed_insert
BEFORE INSERT ON batches
FOR EACH ROW EXECUTE FUNCTION check_batch_closed_insert();

CREATE FUNCTION check_batch_closed_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'completed'
    AND EXISTS (
        SELECT 1
        FROM card_steps s
        WHERE s.card_id = NEW.card_id
            AND s.required = 1
            AND NOT EXISTS (
            SELECT 1
            FROM executions e
            WHERE e.batch_id = NEW.id
                AND e.step_id = s.id
                AND e.status = 'done'
        )
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'steps_pending';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER batch_closed_update
BEFORE UPDATE ON batches
FOR EACH ROW EXECUTE FUNCTION check_batch_closed_update();

CREATE FUNCTION check_closed_step_update() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM batches WHERE id IN (OLD.batch_id, NEW.batch_id) ORDER BY id FOR UPDATE;
    IF OLD.status = 'done'
    AND EXISTS (
        SELECT 1
        FROM batches
        WHERE id = OLD.batch_id
            AND status = 'completed'
    )
        AND (NEW.status <> 'done' OR NEW.batch_id <> OLD.batch_id OR NEW.step_id <> OLD.step_id) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'steps_pending';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER closed_step_update
BEFORE UPDATE ON executions
FOR EACH ROW EXECUTE FUNCTION check_closed_step_update();

CREATE FUNCTION check_closed_step_delete() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM batches WHERE id = OLD.batch_id FOR UPDATE;
    IF OLD.status = 'done'
    AND EXISTS (
        SELECT 1
        FROM batches
        WHERE id = OLD.batch_id
            AND status = 'completed'
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'steps_pending';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER closed_step_delete
BEFORE DELETE ON executions
FOR EACH ROW EXECUTE FUNCTION check_closed_step_delete();
