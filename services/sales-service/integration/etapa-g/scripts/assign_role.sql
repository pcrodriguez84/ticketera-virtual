INSERT INTO identity.user_roles (user_id, role)
VALUES (:'user_id'::uuid, :'role')
ON CONFLICT DO NOTHING;
