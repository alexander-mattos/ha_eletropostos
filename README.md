# ⚡ Eletropostos Próximos para Home Assistant

Integração personalizada para **Home Assistant** (compatível com **HACS**) que localiza eletropostos próximos usando a API v3 do **[Open Charge Map](https://openchargemap.org/develop)**, acompanhando seu `device_tracker` / `person` (ou a localização fixa da casa) e exibindo um cartão customizado com **filtros rápidos**, **lista**, **mapa interativo** e **rotas diretas no Google Maps e Waze**.

Inspirado no projeto brasileiro [`ha_fuel_prices`](https://github.com/dougbaptista/ha_fuel_prices) (Doug Smart Home), adaptado para veículos elétricos.

---

## Recursos

- **Instalação tudo-em-um via HACS:** registra automaticamente o cartão `custom:eletropostos-card` no frontend do Home Assistant (não precisa adicionar recursos Lovelace manualmente nem copiar arquivos para `/config/www`).
- **Localização híbrida inteligente:**
  - Acompanhe um `device_tracker` ou `person` (seu celular ou carro no Companion App) com **debounce por deslocamento** (padrão `≥ 500 m`) e **cooldown de 60 s** (com atualização final garantida quando você para o carro).
  - Fallback automático para `zone.home` se o rastreador ficar temporariamente sem GPS.
  - Suporte também a localização fixa da casa (`zone.home`) ou coordenadas manuais.
- **Cartão customizado (`custom:eletropostos-card`):**
  - Chips clicáveis de **filtro rápido**: `Todos`, `Rápido DC`, `CCS2`, `Tipo 2`, `CHAdeMO`, `GB/T`, `Operacional`, `Grátis`.
  - Ordenação por **Distância** ou **Potência (kW)**.
  - Alternância entre **Lista** e **Mapa interativo** (Leaflet servido localmente pela própria integração).
  - Botões diretos para abrir rota no **Google Maps** e **Waze**.
  - Resiliência a falhas transitórias da API (mantém os últimos dados válidos em cache com aviso discreto em vez de apagar o painel).
  - Suporte automático a tema claro/escuro e idioma (`pt-BR` e `en`).
- **Entidades leves e Mapa nativo:**
  - Sensores de resumo (`nearby`, `nearest`, `nearest_fast`) + botão `refresh` + serviço `eletropostos.refresh`.
  - Entidades efêmeras `geo_location` (sem poluir o Entity Registry nem o histórico do Recorder) para exibir os eletropostos também no **Mapa nativo** do Home Assistant.

---

## Pré-requisitos

1. **Home Assistant** `2024.11.0` ou superior.
2. **HACS** instalado (recomendado).
3. **Chave gratuita da API do Open Charge Map:**
   - Crie uma conta gratuita em [openchargemap.org](https://openchargemap.org/site/loginprovider/register).
   - Acesse **My Profile → My Apps → Register an Application** (ou [openchargemap.org/site/profile/applications](https://openchargemap.org/site/profile/applications)).
   - Copie a **API Key** gerada.

---

## Instalação

### Via HACS (Recomendado)

1. Abra o **HACS** no menu lateral do Home Assistant.
2. Clique nos três pontos no canto superior direito → **Repositórios personalizados** (*Custom repositories*).
3. Adicione a URL deste repositório e selecione a categoria **Integração** (*Integration*).
4. Procure por **Eletropostos Próximos**, clique em **Baixar** (*Download*) e reinicie o Home Assistant.

### Manual

1. Copie a pasta `custom_components/eletropostos` para dentro da pasta `/config/custom_components/` do seu Home Assistant.
2. Reinicie o Home Assistant.

---

## Configuração

1. Vá em **Configurações → Dispositivos e Serviços → Adicionar Integração**.
2. Procure por **Eletropostos Próximos**.
3. **Etapa 1:** Informe sua **Chave da API do Open Charge Map** e um nome (ex.: `Meu Carro` ou `Eletropostos`).
4. **Etapa 2:** Escolha a fonte de localização e ajuste os parâmetros:

| Opção | Padrão | Descrição |
|---|---|---|
| **Fonte de localização** | `device_tracker` / `person` | Acompanha entidade rastreada (com fallback para Casa), Casa fixa (`zone.home`) ou Coordenadas manuais |
| **Raio de busca** | `15 km` | Raio em quilômetros (`1` a `100 km`) |
| **Máximo de eletropostos** | `25` | Limite de estações retornadas pela API (`5` a `50`) |
| **Deslocamento mínimo** | `500 m` | Distância mínima que o `device_tracker` precisa mover para reconsultar (`100` a `5000 m`) |
| **Intervalo periódico** | `30 min` | Atualização periódica automática (`5` a `360 min`) |
| **Mapa nativo (`geo_location`)** | Ativado | Publica pinos efêmeros no Mapa nativo do Home Assistant |

Todos os parâmetros (incluindo a chave da API e o rastreador) podem ser alterados depois em **Configurações → Dispositivos e Serviços → Eletropostos Próximos → Configurar**.

---

## Como adicionar o cartão no painel

O cartão `custom:eletropostos-card` é registrado automaticamente — basta adicionar pelo editor visual (**Adicionar Cartão → Eletropostos Próximos**) ou via YAML:

```yaml
type: custom:eletropostos-card
title: Eletropostos Próximos
entity: sensor.eletropostos_nearby_stations   # opcional se houver apenas 1 instância
initial_limit: 5
default_view: list                   # list ou map
```

### Opções do cartão

| Chave | Tipo | Padrão | Descrição |
|---|---|---|---|
| `entity` | `string` | auto | Entidade `sensor.<nome>_nearby_stations` (obrigatória apenas se você tiver 2+ instâncias) |
| `title` | `string` | nome da entrada | Título exibido no cabeçalho |
| `initial_limit` | `number` | `5` | Quantidade inicial de estações antes do botão "Mostrar mais" |
| `default_view` | `string` | `list` | Visualização inicial: `list` ou `map` |

### Opcional: Mapa nativo do Home Assistant

Como a integração publica entidades efêmeras `geo_location` com `source: eletropostos`, você também pode usar o cartão de Mapa nativo do Home Assistant:

```yaml
type: map
entities:
  - entity: device_tracker.meu_carro
geo_location_sources:
  - eletropostos
```

---

## Entidades e Serviços

Para cada instância configurada (ex.: `Eletropostos`), são criadas as seguintes entidades (os nomes exibidos na interface aparecem automaticamente em português quando o Home Assistant está em `pt-BR`):

- `sensor.<nome>_nearby_stations` — Quantidade de eletropostos encontrados no raio (atributos: `radius_km`, `operational_count`, `fast_dc_count`, `using_fallback`, `is_stale`, `last_updated`, `top_3`).
- `sensor.<nome>_nearest_station` — Distância em `km` do eletroposto mais próximo (atributos com nome, operadora, endereço, potência, conectores e links `google_maps_url` / `waze_url`).
- `sensor.<nome>_nearest_fast_dc_station` — Distância em `km` do eletroposto de **carga rápida DC** (`≥ 50 kW` / DC) mais próximo.
- `button.<nome>_refresh_stations` — Botão para disparar atualização imediata sob demanda.
- `geo_location.*` — Pinos efêmeros de cada eletroposto no raio (removidos automaticamente ao sair do alcance).

### Serviço `eletropostos.refresh`

```yaml
action: eletropostos.refresh
data:
  entry_id: "OPCIONAL_ID_DA_ENTRADA"
```

---

## Desenvolvimento e Testes

```bash
# Testes Python (modelos, API, coordenador, config flow, entidades, WebSocket)
pytest -v

# Testes JavaScript do núcleo do cartão (filtros, ordenação, i18n)
node --test tests/test_card_core.mjs
```

---

## Observações sobre os dados do Open Charge Map

O Open Charge Map é uma base colaborativa aberta:
- Nem todos os eletropostos possuem preço informado (quando existe, é exibido exatamente como reportado no campo `UsageCost`).
- A API não fornece ocupação/vaga livre em tempo real — o indicador de status reflete o status operacional cadastrado no Open Charge Map.
