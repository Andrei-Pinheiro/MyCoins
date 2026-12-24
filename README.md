# MyCoins

Aplicação web de gestão financeira pessoal com HTML, CSS, JavaScript, FastAPI e PostgreSQL.

## Executar com Docker

Instale Docker com Compose. Crie um arquivo local chamado .env na raiz e informe POSTGRES_PASSWORD e MYCOINS_SETUP_TOKEN com valores próprios. Use uma senha adequada para uma URL de conexão ou codifique os caracteres especiais.

Execute na raiz

    docker compose up --build -d

Abra http://localhost:8080. No primeiro acesso, crie uma conta com o código definido em MYCOINS_SETUP_TOKEN.

Para encerrar

    docker compose down

O volume do PostgreSQL preserva os dados entre reinicializações.