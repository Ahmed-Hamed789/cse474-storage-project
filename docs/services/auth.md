# Auth

Registration stores a password hash. Login checks it and records a hashed refresh token with an expiry. Refresh rotates the token. Verification checks the bearer token without issuing another pair. A unique email prevents duplicate accounts.

## Request sequence

![Auth sequence](auth-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Client->>Auth: POST /auth/login
    Auth->>DB: Find user by email
    Auth->>Auth: Check password
    Auth->>DB: Store refresh token hash
    Auth-->>Client: Return token pair
    Metadata->>Auth: GET /auth/verify
    Auth-->>Metadata: User ID and role
~~~

</details>

## Data model

![Auth data model](auth-erDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
erDiagram
    users {
        bigserial id PK
        text name
        text email UK
        text password_hash
        text role
        timestamptz created_at
    }
    refresh_tokens {
        bigserial id PK
        bigint user_id FK
        text token_hash UK
        timestamptz expires_at
    }
    users ||--o{ refresh_tokens : owns
~~~

</details>

### Constraints and indexes

The [schema](../../services/auth/app/schema.sql) defines these keys and validation rules. Identifiers owned by another service are resolved through HTTP.

~~~sql
CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    token_hash TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS refresh_tokens_user_id ON refresh_tokens(user_id);
~~~

## API

| Endpoint | Input | `data` | Errors |
|---|---|---|---|
| `POST /auth/register` | name, email, password | `user_id`, `token` (201) | 409 `EMAIL_TAKEN`, 422 `VALIDATION_ERROR` |
| `POST /auth/login` | email, password | `token`, `refresh_token` | 401 `INVALID_CREDENTIALS` |
| `POST /auth/refresh` | refresh_token | `token`, `refresh_token` | 401 `INVALID_TOKEN` |
| `GET /auth/verify` | Bearer header | `user_id`, `role` | 401 `INVALID_TOKEN` |

[Back to the project](../../README.md)
