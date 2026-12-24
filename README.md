# MyCoins

Aplicação de finanças pessoais em HTML, CSS, JavaScript, FastAPI e PostgreSQL.

## Instalação local

Use Docker com Compose e Python 3.12. Execute na raiz do projeto.

    python -m pip install cryptography==49.0.0
    python scripts/setup.py
    docker compose up --build -d --wait

Instale apenas o certificado público .local/ca.crt gerado por você como autoridade local nos dispositivos que utilizarão o app. Abra https://localhost:8080 e use o código MYCOINS_SETUP_TOKEN do .env para cadastrar uma conta. A renovação anual com python scripts/setup.py --renew exige reinstalar a nova autoridade e recriar os contêineres.

Para acesso opcional na rede privada, passe --lan IP_DO_COMPUTADOR ao setup (e --renew se já gerou os certificados). Suba com docker compose -f compose.yaml -f compose.lan.yaml up --build -d --wait e use HTTPS no IP informado, porta 8080. Restrinja o firewall à rede de confiança.

## Dados

Mantenha o .env original fora do Git e guarde uma cópia segura e separada dos backups. A perda de MYCOINS_DATA_KEY ou MYCOINS_BACKUP_KEY pode impedir a recuperação. Nunca compartilhe chaves privadas. O banco usa um volume persistente. Encerre com docker compose down, sem remover volumes.

Para atualizar uma instalação antiga, preserve o .env e o nome do projeto Compose. Antes de substituir a versão anterior, faça um backup com o banco ativo. Após executar setup.py e antes de subir os serviços atualizados, confirme que há uma cópia recuperável. A migração converte campos privados e encerra as sessões. Entre novamente com a mesma conta.

    python scripts/backup.py
    python scripts/backup.py --verify backups/ARQUIVO.dump.enc
    python scripts/backup.py --restore backups/ARQUIVO.dump.enc

A restauração cria outro banco para conferência e preserva o original. Os arquivos JSON exportados pela interface continuam legíveis e devem ser protegidos.
