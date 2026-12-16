CREATE TABLE IF NOT EXISTS bim_generations (
    id SERIAL PRIMARY KEY,
    user_ip INET NOT NULL,
    element_type VARCHAR(50) NOT NULL,
    params JSONB NOT NULL,
    filename VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_bim_generations_ip ON bim_generations(user_ip);
CREATE INDEX idx_bim_generations_date ON bim_generations(created_at);