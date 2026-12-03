# Receptor — Monitor de Enchentes e Secas

Aplicação desktop (Python + Qt) que recebe as leituras de um sensor ultrassônico
enviadas por um ESP32 via TCP, persiste tudo em SQLite, estima a tendência de
**enchente** ou **seca** e mostra as últimas 30 coletas em um gráfico de linha.

> O firmware do ESP32 fica em `../embarcado/` e **não faz parte deste projeto**:
> não deve ser alterado nem documentado aqui.

---

## 1. Requisitos

| Item | Versão |
|------|--------|
| Python | **3.11 ou superior** (o código usa `enum.StrEnum`) |
| PySide6 | `>=6.7,<7` (o `PySide6` completo inclui o módulo QtCharts) |
| Sistema | Linux, macOS ou Windows com ambiente gráfico |

O QtCharts vem no meta-pacote `PySide6` (via `PySide6-Addons`). Instalar apenas
`PySide6-Essentials` **não** é suficiente.

## 2. Instalação

```bash
cd receptor
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Para rodar os testes, instale também as dependências de desenvolvimento:

```bash
pip install -r requirements-dev.txt
```

## 3. Executando

```bash
cd receptor
python -m src.monitor
```

Opções de linha de comando:

| Flag | Efeito |
|------|--------|
| `--db CAMINHO` | Usa outro arquivo SQLite (padrão: `receptor/data/monitor.db`) |

Também é possível definir o banco pela variável de ambiente `MONITOR_DB`:

```bash
MONITOR_DB=/tmp/monitor-teste.db python -m src.monitor
```

O banco e a pasta `data/` são criados automaticamente na primeira execução.

## 4. Conectando ao ESP32

O ESP32 é o **servidor** TCP (porta **1024**); esta aplicação é o **cliente**.

1. Ligue o ESP32 e abra o *Serial Monitor* (115200 baud) para ler o IP exibido
   na linha `IP: 192.168.x.y`.
2. O firmware espera o primeiro cliente antes de começar a amostrar. Ligue a
   aplicação depois de o ESP estar na rede.
3. Na barra superior, informe o **IP**, confirme a **porta 1024** e clique em
   **Conectar**.
4. O indicador fica verde (`Conectado`) e o gráfico começa a receber lotes a
   cada ~3 s. A coleta ocorre a cada 500 ms, mas o ESP envia em lotes.

Comportamentos importantes do enlace:

- Se a conexão cair, a aplicação tenta reconectar a cada 3 s, indefinidamente.
- Ao reconectar, o ESP descarta o que foi coletado durante a falha; a aplicação
  abre uma **nova sessão** e recomeça a numeração das amostras.
- Se aparecer `Conectado` mas nenhum dado chegar por mais de 10 s, a barra
  mostra o aviso `conectado, sem dados`. Verifique alimentação do sensor, rede
  Wi-Fi e o IP informado.
- A aplicação **não envia** nada ao ESP; o firmware ignora leitura.

## 5. Simulando o ESP (sem hardware)

O script `tools/sim_esp.py` abre um servidor TCP na porta 1024 e emula o
firmware. Ele aceita um cliente por vez e usa o mesmo enquadramento JSON.

### 5.1 Cenários sintéticos

```bash
# terminal 1
python tools/sim_esp.py --scenario enchente --seed 42

# terminal 2
python -m src.monitor        # conecte em 127.0.0.1:1024
```

| Cenário | Comportamento |
|---------|---------------|
| `normal` | distância ~40 cm com ruído pequeno |
| `enchente` | distância diminui a `--rate` cm/s (padrão 3,2) |
| `seca` | distância aumenta a `--rate` cm/s (padrão 0,65) |
| `ruido` | ~40 cm com ruído de ±1 cm |
| `parado` | 40 cm constante |

`--rate` sobrescreve a taxa do cenário; `--seed` torna o ruído reprodutível.

### 5.2 Reproduzindo uma lista de distâncias

```bash
python tools/sim_esp.py --values-file examples/enchente.json
```

O arquivo pode ser uma lista simples:

```json
[40.0, 38.4, 36.8, 35.2]
```

ou um objeto com metadados:

```json
{
  "values": [40.0, 38.4, 36.8],
  "interval_ms": 500,
  "flush_ms": 3000,
  "on_end": "hold"
}
```

- Cada item da lista é **uma amostra**, consumida a cada `interval_ms`.
- O lote é enviado a cada `flush_ms` (recortando a fila em 16 amostras, como o
  firmware).
- `on_end`: `hold` (repete o último valor — padrão), `loop` (recomeça) ou
  `stop` (envia o último lote e encerra a conexão).
- Flags de linha de comando sobrescrevem os metadados do arquivo.
- `--compat json` (padrão) envia **JSON válido**; `--compat legacy` reproduz o
  formato antigo com vírgula final, útil só para testar a tolerância do
  receptor.

Exemplos prontos em `receptor/examples/`:

| Arquivo | Efeito esperado em ~12 s |
|---------|--------------------------|
| `enchente.json` | 40 → 8 cm em 10 s → **ENCHENTE** |
| `seca.json` | 5 → 18 cm em 10 s → **SECA** |
| `normal.json` | 60 → 28 cm em 10 s → **NORMAL** |

### 5.3 Outras flags do simulador

| Flag | Padrão | Descrição |
|------|--------|-----------|
| `--host` | `0.0.0.0` | interface de escuta |
| `--port` | `1024` | porta TCP |
| `--interval` | `500` | ms entre amostras |
| `--flush` | `3000` | ms entre lotes |
| `--quiet` | desligado | silencia o log de lotes |

## 6. Interface

```
┌────────────────────────────────────────────────────────────────────┐
│ [IP: 192.168.0.10] [Porta: 1024] [Conectar]   ● Conectado  ...     │
├───────────────────────────┬────────────────────────────────────────┤
│ ESTADO ATUAL              │  Últimas 30 coletas (15 s nominais)    │
│   ENCHENTE                │                                        │
│   taxa +192,0 cm/min      │        gráfico de linha                │
│   distância 8,0 cm        │                                        │
│                           │                                        │
│ PARÂMETROS                │                                        │
│   ...                     │  [ ] Inverter eixo                     │
├───────────────────────────┴────────────────────────────────────────┤
│ Sessão 7 · 42 amostras · 9 lotes · tempo inferido · data/monitor.db│
└────────────────────────────────────────────────────────────────────┘
```

- **Barra de conexão**: IP (IPv4 ou hostname), porta, botão Conectar/Desconectar,
  indicador colorido, motivo de erro e idade da última coleta.
- **Cartão de estado**: `ENCHENTE`, `SECA`, `NORMAL` ou `INDETERMINADO`, com a
  taxa (cm/min) e a distância atual. É uma **previsão de tendência**, não um
  alarme de que a enchente/seca já começou.
- **Parâmetros**: aplicados imediatamente e persistidos no banco. `Padrões`
  restaura os valores originais (com confirmação).
- **Gráfico**: últimas `chart_window` amostras (30 por padrão) da sessão atual.
  O eixo Y mostra a distância medida; distância **menor** significa água **mais
  alta**. A opção “Inverter eixo” coloca as distâncias menores no topo.
- **Barra de status**: sessão, amostras/lotes, modo de timestamp com desvio
  médio em relação ao modo alternativo e caminho do banco.

Ao abrir a aplicação, o gráfico carrega as 30 últimas amostras da sessão mais
recente do banco. Ao conectar, o gráfico é limpo e passa a mostrar apenas a
sessão corrente.

## 7. Como a detecção funciona

O sensor informa a **distância até a água** em cm. Logo, distância diminuindo =
água subindo; distância aumentando = água descendo.

1. A cada lote recebido, a aplicação pega as amostras dos **últimos
   `eval_window_s`** (10 s por padrão) da sessão atual e ignora outliers.
2. Calcula a inclinação da reta por **mínimos quadrados** sobre
   `(tempo, distância)` e converte para cm/min.
3. `taxa de subida = −inclinação_cm_s × 60` (positiva = subindo).
4. Classifica:
   - **enchente**: subida > `flood_rise_cm_min` **e** distância < `flood_distance_cm`;
   - **seca**: descida > `drought_fall_cm_min` **e** distância < `drought_distance_cm`;
   - **normal**: janela válida sem condição acima;
   - **indeterminado**: menos de `min_samples` amostras válidas na janela.
5. Os limiares são comparados de forma **estrita** (`>` e `<`).
6. A predição só é gravada no banco quando o estado **muda** (ou na primeira
   avaliação da sessão), junto de um snapshot dos parâmetros usados.

Valores padrão (espelham `plan/main.md`):

| Parâmetro | Padrão | Significado |
|-----------|--------|-------------|
| `flood_rise_cm_min` | 6,0 | subida mínima para enchente (cm/min) |
| `flood_distance_cm` | 12,0 | distância máxima para enchente (cm) |
| `drought_fall_cm_min` | 2,0 | descida mínima para seca (cm/min) |
| `drought_distance_cm` | 20,0 | distância máxima para seca (cm) |
| `eval_window_s` | 10,0 | janela de avaliação (s) |
| `sample_interval_ms` | 500 | intervalo nominal entre amostras |
| `min_samples` | 4 | amostras válidas mínimas na janela |
| `max_distance_cm` | 0 | teto opcional de distância (0 = desativado) |
| `chart_window` | 30 | amostras exibidas no gráfico |
| `esp_port` | 1024 | porta TCP do ESP |
| `timestamp_mode` | `index` | modo de inferência de tempo |

### 7.1 Timestamps

O ESP não envia o instante da coleta. A aplicação infere:

- **`index` (padrão)**: `t0 + seq × 500 ms`, onde `t0` é o instante em que o
  TCP conectou e `seq` numera as amostras da sessão. Coincide com o firmware
  atual, que envia todas as amostras coletadas.
- **`batch`**: ancora o último item de cada lote no instante de chegada e mantém
  o espaçamento interno de 500 ms, garantindo timestamps monotônicos. Use se
  houver perda de amostras.

O banco guarda `sample_time_ms` (inferido) e `received_at_ms` (chegada do lote).
O aviso de `tempo inferido` na barra de status mostra a diferença média entre os
dois modos, útil para diagnóstico.

### 7.2 Outliers

- `distance_cm <= 0` é sempre tratado como inválido (timeout do sensor).
- Se `max_distance_cm > 0`, valores acima desse teto também são inválidos.
- Amostras inválidas continuam no gráfico, mas **não** entram na taxa nem na
  escolha do nível.

## 8. Banco de dados

SQLite em `receptor/data/monitor.db` (WAL). Tabelas:

| Tabela | Conteúdo |
|--------|----------|
| `connection` | sessões: IP, porta, início/fim, motivo, modo de timestamp |
| `sample` | amostras: `seq`, `batch_seq`, tempo inferido/chegada, distância, outlier, payload |
| `prediction` | mudanças de estado: taxa, distância, nº de amostras e snapshot dos parâmetros |
| `settings` | parâmetros atuais (chave/valor) |
| `schema_version` | versão do schema (migrações idempotentes) |

Consultas úteis:

```bash
sqlite3 data/monitor.db "SELECT * FROM connection ORDER BY id DESC LIMIT 3;"
sqlite3 data/monitor.db "SELECT seq, sample_time_ms, distance_cm FROM sample ORDER BY id DESC LIMIT 10;"
sqlite3 data/monitor.db "SELECT state, rise_rate_cm_min, distance_cm FROM prediction ORDER BY id DESC LIMIT 5;"
```

Os parâmetros sobrevivem a reinícios. Bancos antigos mantêm os valores gravados;
os padrões do código só são semeados quando a chave não existe.

## 9. Testes

```bash
cd receptor
pytest -q
```

Cobrem parser (JSON, fragmentação, vírgula final legada), relógio de timestamps,
motor de avaliação, repositório SQLite e o simulador. A interface Qt **não** tem
testes automatizados.

## 10. Estrutura

```
receptor/
├── AGENTS.md              # guia para agentes de IA
├── README.md              # este arquivo
├── requirements*.txt
├── examples/              # listas JSON para o simulador
├── src/monitor/
│   ├── __main__.py        # entrada: python -m src.monitor
│   ├── config.py          # constantes, caminho do banco, now_ms()
│   ├── domain/            # modelos, regras e validação
│   ├── infra/             # TCP/parser, timestamps, SQLite
│   ├── services/          # Collector (orquestração)
│   └── ui/                # janela, barra, painel, cartão, gráfico
├── tests/
└── tools/sim_esp.py       # simulador do ESP32
```

## 11. Problemas comuns

| Sintoma | Causa provável / solução |
|---------|--------------------------|
| `ModuleNotFoundError: PySide6` | instale `pip install -r requirements.txt` no venv correto |
| Erro ao importar `PySide6.QtCharts` | falta o pacote completo (Addons); use `PySide6`, não `PySide6-Essentials` |
| `StrEnum` não existe | Python < 3.11; use 3.11+ |
| `qt.qpa.plugin: could not connect to display` | ambiente sem GUI; rode na sessão gráfica |
| `Conectado` e nenhum ponto | sensor/rede/IP; veja o aviso de “sem dados” após 10 s |
| Simulador: `Address already in use` | outra instância na porta 1024; use `--port` e mude a porta na UI |
| Gráfico/estado “INDETERMINADO” por muito tempo | poucas amostras na janela; verifique o intervalo e o modo de timestamp |

## 12. Limitações conhecidas

- Um dispositivo por vez; sem autenticação, alarme sonoro ou notificações.
- A inferência de tempo depende de o firmware enviar todas as amostras; se
  houver perda, prefira o modo `batch`.
- O ESP real pode demorar a liberar uma reconexão (só reatribui o cliente quando
  detecta a queda). Nesse caso, reinicie o ESP.
- Outros sensores (temperatura, umidade, bóia) ainda não são enviados pelo
  firmware; o banco guarda o payload bruto para evolução futura.
