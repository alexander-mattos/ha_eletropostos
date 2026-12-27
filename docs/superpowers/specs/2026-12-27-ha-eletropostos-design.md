# Design — Integração Home Assistant: Eletropostos Próximos (Open Charge Map)

**Data:** 2026-12-27  
**Repositório proposto:** `ha_eletropostos` (`custom_components/eletropostos`)  
**Status:** Rascunho para revisão técnica e aprovação

---

## 1. Intenção e Motivação

Permitir que o usuário do Home Assistant abra seu painel (em casa ou no celular via Companion App) e localize rapidamente os **eletropostos mais próximos** da sua posição atual para decidir onde recarregar o veículo elétrico — com a mesma praticidade visual da integração brasileira [`ha_fuel_prices`](https://github.com/dougbaptista/ha_fuel_prices) (Doug Smart Home), porém adaptada à realidade de veículos elétricos usando a API v3 do **Open Charge Map (OCM)**.

Quando abrir o painel, o usuário precisa bater o olho e resolver em segundos:
1. Qual eletroposto está mais perto de onde estou agora;
2. Se tem o conector certo e potência adequada (carga lenta AC vs. carga rápida DC);
3. Se está reportado como operacional (e eventual informação de custo);
4. Abrir imediatamente a rota no **Waze** ou **Google Maps**.

---

## 2. Objetivos, Não-Objetivos e Anti-Objetivos

### Objetivos
- **Instalação simples via HACS** em repositório único (integração Python + cartão Lovelace registrado automaticamente, sem cadastro manual de recurso JS).
- **Localização híbrida**, com foco principal no acompanhamento de uma entidade **`device_tracker`** (ou `person`), além de suporte opcional a localização fixa (`zone.home` ou coordenadas manuais) e fallback seguro para `zone.home`.
- **Busca ampla + filtros rápidos no cartão:** a integração traz todos os eletropostos próximos dentro do raio configurado, e o cartão `custom:eletropostos-card` oferece chips clicáveis de filtro rápido (Tipo 2, CCS2, CHAdeMO, Carga Rápida DC, Operacionais, Grátis) e alternância entre **Lista** e **Mapa**.
- **Atalhos diretos de navegação** (Google Maps e Waze) em cada eletroposto.
- **Sensores de resumo** e entidades efêmeras `geo_location` para automações e integração com o **Mapa nativo** do Home Assistant.
- Interface, entidades e fluxo de configuração em **Português (pt-BR)**, com suporte também a **Inglês (en)**.

### Não-Objetivos (fora de escopo na v1)
- Disponibilidade/ocupação de vaga em tempo real (a API do Open Charge Map não fornece telemetria em tempo real de conectores ocupados).
- Tabela padronizada de preços por kWh (o campo `UsageCost` do OCM é texto livre e frequentemente vazio no Brasil; exibiremos o texto quando existir, sem tentar montar ranking de preço como no `ha_fuel_prices`).
- Planejamento de rotas multi-paradas para viagens longas (estilo ABRP).
- Cadastro/edição manual de eletropostos pelo usuário dentro do Home Assistant (submissão de dados de volta ao OCM).

### Anti-Objetivos (o que seria um fracasso mesmo funcionando tecnicamente)
- **Poluir o Entity Registry ou o banco Recorder** criando e abandonando dezenas de sensores permanentes a cada deslocamento do `device_tracker`.
- **Disparar tempestade de chamadas na API** enquanto o usuário está dirigindo (cada pequeno update de GPS chamando a API sem filtro de distância mínima e cooldown).
- **Exigir configuração manual trabalhosa** em YAML ou copiar arquivos `.js` manualmente para `/config/www`.

---

## 3. Restrições e Realidades Técnicas

1. **Open Charge Map API v3 (`GET https://api.openchargemap.io/v3/poi/`):**
   - Exige **API key** gratuita (enviada via header `X-API-Key`).
   - Parâmetros principais usados: `output=json`, `compact=false`, `verbose=false`, `latitude`, `longitude`, `distance`, `distanceunit=KM`, `maxresults`.
   - Campos relevantes por estação: `ID`, `AddressInfo` (`Title`, `AddressLine1`, `Town`, `StateOrProvince`, `Latitude`, `Longitude`, `Distance`, `AccessComments`), `OperatorInfo` (`Title`, `WebsiteURL`, `PhonePrimaryContact`), `StatusType` (`ID`, `Title`, `IsOperational`), `UsageType` (`Title`, `IsPayAtLocation`, `IsMembershipRequired`), `UsageCost`, `NumberOfPoints`, `DateLastStatusUpdate`, `Connections` (`ConnectionTypeID`, `ConnectionType.Title`, `LevelID`, `Level.IsFastChargeCapable`, `CurrentTypeID`, `PowerKW`, `Amps`, `Voltage`, `Quantity`, `StatusType.IsOperational`).
   - Os dados de `UsageCost`, `OperatorInfo` e `StatusType` podem vir nulos ou incompletos; todo o parser deve ser defensivo.
2. **Home Assistant (alvo mínimo `2024.11.0+`):**
   - Registro automático de frontend via `hass.http.async_register_static_paths([StaticPathConfig(...)])` + `add_extra_js_url(hass, url_com_versao)` (e `remove_extra_js_url` no unload quando a última entrada for removida).
   - Limite de 16 KB por atributo no Recorder do HA: listas grandes de estações **não** devem ir nos atributos de estado de um `sensor`; o cartão consulta a lista completa via **comando WebSocket** próprio da integração.
   - Entidades `geo_location` (`GeolocationEvent`) sem `unique_id` persistido são efêmeras (aparecem no Mapa nativo enquanto ativas e são removidas com `async_remove(force_remove=True)` sem deixar rastros no Entity Registry).

---

## 4. Abordagens Consideradas e Escolha

| Abordagem | Resumo | Trade-offs | Decisão |
|---|---|---|---|
| **A — Integração Tudo-em-Um (HACS) com Sensores de Resumo + `geo_location` + WebSocket + Cartão Embutido** | Entidades estáveis de resumo + `geo_location` efêmero para o Mapa nativo + WebSocket para o cartão customizado auto-registrado com filtros rápidos, lista, mapa e rotas. | Um pouco mais estruturado na camada WebSocket, mas zero poluição no Entity Registry/Recorder com `device_tracker` móvel e instalação em 1 passo via HACS. | **Escolhida pelo usuário** |
| **B — Uma entidade permanente por eletroposto + Cartão** | Espelha 1:1 o modelo de postos fixos do `ha_fuel_prices`. | Quebra com `device_tracker` móvel: gera dezenas de entidades órfãs/indisponíveis e histórico sujo toda vez que o usuário muda de região. | Descartada |
| **C — Apenas Backend (`sensor` + `geo_location`) + Cards Nativos/YAML** | Sem cartão JS próprio; depende de YAML com Map Card + Markdown/`auto-entities`. | Menos código JS, mas perde os filtros rápidos clicáveis no cartão e exige montagem manual no dashboard. | Descartada |

---

## 5. Decisões do Usuário vs. Decisões Propostas pelo Autor

### Definido explicitamente pelo usuário
- Projeto para **Home Assistant**, inspirado no `ha_fuel_prices` do Doug Smart Home, usando a **API do Open Charge Map**.
- Objetivo principal: abrir o painel e localizar os eletropostos mais próximos para eventual recarga.
- **Modo híbrido de localização** (casa ou entidade rastreada), sendo o uso principal via **`device_tracker`**.
- **Buscar todos os eletropostos** da região e oferecer **filtros rápidos diretamente no cartão**.
- **Abordagem A** (tudo-em-um HACS com sensores de resumo, `geo_location` efêmero, WebSocket e cartão customizado auto-registrado).

### Decisões propostas pelo autor (para validação na revisão)
1. **Nome do domínio e cartão:** domínio `eletropostos`, cartão `custom:eletropostos-card`, serviço `eletropostos.refresh`, comando WebSocket `eletropostos/get_stations`.
2. **Parâmetros padrão no Config Flow / Options Flow:**
   - Raio de busca: `15 km` (faixa: 1 a 100 km)
   - Máximo de resultados: `25` estações (faixa: 5 a 50)
   - Distância mínima de deslocamento para reconsultar: `500 m` (faixa: 100 a 5000 m)
   - Cooldown mínimo entre reconsultas automáticas por movimento: `60 s` (evita flood em rodovia)
   - Intervalo periódico de atualização: `30 min` (faixa: 5 a 360 min)
   - Entidades `geo_location` no Mapa nativo: **ativado por padrão** (opcional nas Opções)
3. **Critério de "Carga Rápida (DC)":** estação considerada DC rápida quando possui pelo menos um conector com `PowerKW >= 50` **ou** `LevelID == 3` **ou** `CurrentTypeID == 30` (DC).
4. **Critério de "Grátis":** heurística conservadora sobre `UsageCost` (ex.: `free`, `grátis`, `gratuito`, `r$ 0`, `0,00` sem valores maiores) ou `UsageType` marcado como gratuito sem pagamento no local; quando `UsageCost` é vazio/desconhecido, **não** marca como grátis.
5. **Visualização de Mapa no Cartão:** modo **Lista** como padrão (mais rápido para bater o olho) com botão de alternância para modo **Mapa** interativo dentro do cartão usando **Leaflet** servido localmente pela própria pasta `frontend/` da integração (evitando dependência de CDN externa para JS/CSS; tiles do OpenStreetMap carregados normalmente pelo navegador). *Nota:* o usuário também pode usar o Map Card nativo do Home Assistant apontando para `geo_location_sources: ["eletropostos"]`.
6. **Comportamento em falhas transitórias e fallback do `device_tracker` (decisão do autor):**
   - Se o `device_tracker` ficar sem coordenadas (`unavailable`/`unknown`), faz fallback automático para `zone.home` (se disponível) e sinaliza `using_fallback: true` no cartão e nos atributos.
   - Em falha transitória da API (`429`, `5xx`, timeout ou queda temporária de rede), **mantém o último conjunto válido de dados ativo** nos sensores, no mapa (`geo_location` retidos) e no cartão, marcando `is_stale: true` e `last_error` nos metadados/atributos e exibindo aviso discreto no cartão — evitando que o painel fique em branco durante um túnel ou oscilação de sinal móvel. As entidades só ficam `unavailable` se **nunca** houve uma consulta bem-sucedida desde o carregamento ou em erro de autenticação (`401`/`403` via `ConfigEntryAuthFailed`).
7. **Internacionalização (`pt-BR` + `en`) padronizada (decisão do autor):**
   - Entidades seguem o padrão oficial do Home Assistant (`has_entity_name = True` + `translation_key`): os `entity_id` seguem os slugs em inglês gerados a partir de `strings.json` (ex.: `sensor.eletropostos_nearby`, `sensor.eletropostos_nearest`, `sensor.eletropostos_nearest_fast`, `button.eletropostos_refresh`), enquanto os nomes exibidos na interface aparecem automaticamente em português (`pt-BR`) ou inglês (`en`) conforme o idioma do Home Assistant.
   - O payload WebSocket usa códigos neutros de idioma (`status_code`: `"operational" | "non_operational" | "unknown"`, `category`: `"ccs2" | "type2" | "chademo" | "gbt" | "type1" | "other"`) além do texto cru da API quando útil; o cartão `eletropostos-card.js` traduz rótulos, filtros, mensagens e formatação numérica (`1,4 km` vs `1.4 km`) com base em `hass.language` (padrão `pt-BR` quando começa com `pt`, senão `en`).
8. **Sem dependência Python externa fora do núcleo do HA:** usar `aiohttp` via `async_get_clientsession(hass)` (já incluso no Home Assistant), garantindo instalação limpa e rápida.

---

## 6. Arquitetura Detalhada

### 6.1 Estrutura do Repositório (compatível com HACS)

```text
ha_eletropostos/
├── hacs.json
├── README.md
├── docs/
│   └── superpowers/
│       └── specs/
│           └── 2026-12-27-ha-eletropostos-design.md
├── custom_components/
│   └── eletropostos/
│       ├── __init__.py            # Setup, static paths, add_extra_js_url, serviços, WS
│       ├── manifest.json          # dependencies: ["frontend", "http"], iot_class: cloud_polling
│       ├── const.py               # Constantes, defaults, mapeamento de conectores OCM
│       ├── config_flow.py         # ConfigFlow + OptionsFlow (valida API key e entidade)
│       ├── api.py                 # Cliente assíncrono Open Charge Map v3
│       ├── models.py              # Dataclasses ChargingStation, Connector, CoordinatorData
│       ├── coordinator.py         # DataUpdateCoordinator + listener de device_tracker/person
│       ├── sensor.py              # Sensores de resumo (total, mais próximo, rápido mais próximo)
│       ├── button.py              # Botão de atualização manual sob demanda
│       ├── geo_location.py        # Entidades efêmeras GeolocationEvent para o Mapa nativo
│       ├── websocket_api.py       # Comando WS eletropostos/get_stations
│       ├── services.yaml          # Definição do serviço eletropostos.refresh
│       ├── strings.json           # Strings base (en)
│       ├── translations/
│       │   ├── en.json
│       │   └── pt-BR.json
│       └── frontend/
│           ├── eletropostos-card.js   # Web Component + Editor visual
│           └── vendor/                # Leaflet JS/CSS local (se modo mapa embutido ativo)
└── tests/
    ├── conftest.py
    ├── test_api.py
    ├── test_coordinator.py
    ├── test_config_flow.py
    ├── test_sensor.py
    ├── test_geo_location.py
    └── test_websocket.py
```

### 6.2 Fluxo de Configuração (`ConfigFlow` e `OptionsFlow`)

1. **Etapa 1 — Credenciais e Nome:**
   - `api_key` (obrigatório, máscara de senha no formulário) — validado com chamada leve ao OCM (`maxresults=1`, coordenadas da `zone.home` ou padrão São Paulo se HA não tiver coordenadas). Erros específicos: `invalid_auth` (401/403), `cannot_connect` (rede/timeout), `unknown`.
   - `name` (opcional, padrão `"Eletropostos"` — permite cadastrar múltiplas instâncias, ex. carro 1 e carro 2).
2. **Etapa 2 — Localização e Parâmetros de Busca:**
   - `location_mode`: `"entity"` (Acompanhar `device_tracker` / `person`, padrão) ou `"home"` (Usar localização fixa da casa `zone.home`) ou `"manual"` (Coordenadas fixas latitude/longitude).
   - `tracker_entity` (seletor de entidade nos domínios `device_tracker` e `person`, obrigatório se `location_mode == "entity"`).
   - `latitude` / `longitude` (se `location_mode == "manual"`).
   - `radius_km`: padrão `15` (1–100).
   - `max_results`: padrão `25` (5–50).
   - `min_distance_m`: padrão `500` (100–5000; usado quando `location_mode == "entity"`).
   - `scan_interval_min`: padrão `30` (5–360).
   - `enable_geo_location`: padrão `true`.
3. **OptionsFlow:** permite ajustar todos os parâmetros acima (incluindo trocar o `device_tracker`, raio, intervalo ou API key) sem remover e recriar a integração, recarregando a entrada automaticamente ao salvar.

### 6.3 Normalização dos Dados da API (`api.py` + `models.py`)

Mapeamento de categorias de conectores (para os chips de filtro rápido):
- **`ccs2`**: `ConnectionTypeID == 33` (CCS Type 2 / Combo 2)
- **`type2`**: `ConnectionTypeID in (25, 1036)` (Type 2 Socket / Tethered)
- **`chademo`**: `ConnectionTypeID == 2` (CHAdeMO)
- **`gbt`**: `ConnectionTypeID in (1038, 1039, 1040)` ou título contendo `"GB/T"` / `"GB-T"`
- **`type1`**: `ConnectionTypeID in (1, 32)` (Type 1 J1772 / CCS Type 1)
- **`other`**: demais conectores (ex.: tomada industrial, Schuko, Wall Outlet)

Para cada estação (`ChargingStation`):
- `id` (`int`): OCM POI ID
- `title` (`str`): `AddressInfo.Title` (fallback `"OCM #<id>"`)
- `operator` (`str | None`): `OperatorInfo.Title`
- `address` (`str`): composição limpa de `AddressLine1`, `Town`, `StateOrProvince`
- `access_comments` (`str | None`)
- `latitude`, `longitude` (`float`)
- `distance_km` (`float`): calculada via Haversine contra a coordenada de referência (ordenada crescente)
- `is_operational` (`bool | None`): `StatusType.IsOperational`
- `status_code` (`str`): código neutro de idioma (`"operational"` se `is_operational is True`, `"non_operational"` se `is_operational is False`, `"unknown"` se `None`)
- `status_title` (`str | None`): `StatusType.Title` original do OCM (opcional para diagnóstico)
- `usage_cost` (`str | None`) e `is_free` (`bool`)
- `is_membership_required` (`bool`)
- `max_power_kw` (`float | None`): maior `PowerKW` entre os conectores
- `is_fast_dc` (`bool`)
- `total_points` (`int`): soma de `Quantity` dos conectores ou `NumberOfPoints`
- `connectors` (`list[Connector]`): lista deduplicada/agrupada por tipo+potência com `category` (`ccs2`/`type2`/`chademo`/`gbt`/`type1`/`other`), `raw_title` (`str`), `power_kw`, `current_type` (`AC`/`DC`/None), `quantity`, `is_operational`
- `connector_categories` (`list[str]`): conjunto único de categorias presentes na estação (facilita filtragem instantânea no frontend)
- `last_status_update` (`str | None`): ISO timestamp do OCM
- `google_maps_url`: `https://www.google.com/maps/dir/?api=1&destination={lat},{lon}`
- `waze_url`: `https://waze.com/ul?ll={lat},{lon}&navigate=yes`

### 6.4 Coordenador e Ciclo de Atualização (`coordinator.py`)

- Herda de `DataUpdateCoordinator[CoordinatorData]`, com `update_interval = timedelta(minutes=scan_interval_min)`.
- Quando `location_mode == "entity"`:
  - Registra `async_track_state_change_event(hass, [tracker_entity], _handle_tracker_change)`.
  - Ao receber novo estado do `device_tracker`/`person`:
    1. Extrai `latitude` e `longitude` dos atributos. Se ausentes, ignora (próximo refresh usa fallback se necessário).
    2. Calcula distância Haversine até `(last_query_lat, last_query_lon)`.
    3. Se distância `>= min_distance_m` **e** tempo desde a última consulta `>= 60 s` (cooldown), dispara `async_request_refresh()`.
    4. Se estiver dentro do cooldown mas já se moveu `>= min_distance_m`, agenda um único timer pendente para o fim do cooldown (trailing debounce) para garantir que a posição final ao parar o carro seja atualizada!
- Atualização manual (`button.atualizar_eletropostos` ou serviço `eletropostos.refresh`):
  - Re-lê imediatamente a coordenada atual do `device_tracker` (ou casa/manual) e chama `async_refresh()`, sujeito apenas a proteção mínima de 10 s contra cliques repetidos.
- Erros HTTP e resiliência (cache de último dado válido):
  - `401` / `403` -> levanta `ConfigEntryAuthFailed` (abre notificação de reautenticação no HA e marca entidades indisponíveis).
  - `429` / `5xx` / timeout / erro de rede:
    - Se **já existir** `self.data` válido de uma consulta anterior: o coordenador retorna uma cópia atualizada de `self.data` com `is_stale = True` e `last_error = "<mensagem>"` (registrando `warning` no log), mantendo os sensores ativos, os pinos `geo_location` retidos no mapa e o cartão funcional com banner discreto de aviso de dados em cache.
    - Se **ainda não existir** nenhum dado válido (ex.: falha na primeira carga): levanta `UpdateFailed`, marcando as entidades como `unavailable` até a próxima tentativa bem-sucedida.
  - Em qualquer atualização bem-sucedida subsequente, reseta `is_stale = False` e `last_error = None`.

### 6.5 Entidades Expostas

Agrupadas sob um único `DeviceInfo` por entrada de configuração (ex.: `"Eletropostos"`), usando `has_entity_name = True` e `translation_key` (nomes exibidos em `pt-BR` ou `en` conforme o idioma do HA; `entity_id` padronizados a partir das chaves base):

| Entidade (`translation_key`) | Tipo | Estado | Atributos principais |
|---|---|---|---|
| `sensor.<nome>_nearby` (`nearby`) | `SensorEntity` | Quantidade total de estações no raio (`int`) | `entry_id`, `location_mode`, `source_entity`, `using_fallback`, `is_stale`, `last_error`, `reference_lat`, `reference_lon`, `radius_km`, `operational_count`, `fast_dc_count`, `last_updated`, `top_3` (resumo leve das 3 mais próximas para templates) |
| `sensor.<nome>_nearest` (`nearest`) | `SensorEntity` (`DISTANCE`, `km`) | Distância do eletroposto mais próximo (`float`) | `station_id`, `name`, `operator`, `address`, `max_power_kw`, `is_fast_dc`, `connectors_summary`, `is_operational`, `status_code`, `usage_cost`, `latitude`, `longitude`, `google_maps_url`, `waze_url` |
| `sensor.<nome>_nearest_fast` (`nearest_fast`) | `SensorEntity` (`DISTANCE`, `km`) | Distância do eletroposto DC rápido mais próximo (`float` ou `None`) | Mesmos atributos do sensor mais próximo |
| `button.<nome>_refresh` (`refresh`) | `ButtonEntity` | — | Aciona atualização imediata sob demanda |
| `geo_location.<nome>_<poi_id>` *(opcional, padrão ativo)* | `GeolocationEvent` (efêmero, sem `unique_id`) | Distância em `km` | `source: "eletropostos"`, `latitude`, `longitude`, `operator`, `max_power_kw`, `connectors_summary`, `is_fast_dc`, `is_operational`, `status_code`, `google_maps_url`, `waze_url` |

### 6.6 Contrato WebSocket (`websocket_api.py`)

Comando: `eletropostos/get_stations`
- **Entrada:** `{ "type": "eletropostos/get_stations", "entry_id": "<opcional>", "entity_id": "<opcional>" }`
  - Se `entry_id` for fornecido, busca essa entrada.
  - Se `entity_id` for fornecido (ex.: `sensor.eletropostos_nearby`), resolve a `entry_id` correspondente.
  - Se nenhum for fornecido e houver apenas 1 entrada ativa, usa-a automaticamente.
- **Saída:**
  ```json
  {
    "entry_id": "...",
    "title": "Eletropostos",
    "meta": {
      "reference_lat": -23.5505,
      "reference_lon": -46.6333,
      "source_label": "Meu Celular",
      "using_fallback": false,
      "is_stale": false,
      "last_error": null,
      "radius_km": 15,
      "last_updated": "2026-12-27T14:30:00+00:00",
      "total_count": 18
    },
    "stations": [
      {
        "id": 123456,
        "title": "Shopping Exemplo - Estacionamento G1",
        "operator": "Tupinambá",
        "address": "Av. Paulista, 1000 - São Paulo, SP",
        "distance_km": 1.4,
        "latitude": -23.5614,
        "longitude": -46.6559,
        "is_operational": true,
        "status_code": "operational",
        "status_title": "Operational",
        "usage_cost": "R$ 2,40/kWh",
        "is_free": false,
        "max_power_kw": 120.0,
        "is_fast_dc": true,
        "total_points": 3,
        "connector_categories": ["ccs2", "type2"],
        "connectors": [
          {"category": "ccs2", "raw_title": "CCS (Type 2)", "power_kw": 120.0, "current_type": "DC", "quantity": 2, "is_operational": true},
          {"category": "type2", "raw_title": "Type 2 (Socket Only)", "power_kw": 22.0, "current_type": "AC", "quantity": 1, "is_operational": true}
        ],
        "google_maps_url": "https://www.google.com/maps/dir/?api=1&destination=-23.5614,-46.6559",
        "waze_url": "https://waze.com/ul?ll=-23.5614,-46.6559&navigate=yes"
      }
    ]
  }
  ```

### 6.7 Cartão Customizado (`custom:eletropostos-card`)

**Esboço visual do cartão:**

```text
+---------------------------------------------------------------+
| ⚡ Eletropostos Próximos                   [Mapa]  [↻ Atual.] |
| 📍 Meu Celular · Raio 15 km · 12 encontrados · há 3 min       |
+---------------------------------------------------------------+
| [Todos] [⚡ Rápido DC] [CCS2] [Tipo 2] [CHAdeMO] [✓ Operac.]  |
| [Grátis]                                  Ordenar: [Distância]|
+---------------------------------------------------------------+
| ● Shopping Exemplo - G1                              1,4 km   |
|   Tupinambá · Av. Paulista, 1000                              |
|   [⚡ 120 kW DC] [2x CCS2] [1x Tipo 2 · 22 kW]   R$ 2,40/kWh  |
|   [🗺 Google Maps]  [🚗 Waze]                                 |
+---------------------------------------------------------------+
| ● Supermercado Central                               2,1 km   |
|   Volvo / Shell Recharge · Rua Augusta, 500                   |
|   [⚡ 60 kW DC] [1x CCS2] [1x CHAdeMO]           Operacional  |
|   [🗺 Google Maps]  [🚗 Waze]                                 |
+---------------------------------------------------------------+
|                   [ Mostrar mais (10 restantes) ]             |
+---------------------------------------------------------------+
```

**Comportamento do cartão:**
- **Auto-registro:** carregado automaticamente em todos os dashboards via `add_extra_js_url`, registrado em `window.customCards` com `type: "eletropostos-card"`, `name: "Eletropostos Próximos"`, `preview: true` e `getConfigElement()` (editor visual simples para selecionar a entidade, título, limite inicial de itens visíveis e filtros padrão).
- **Reatividade:** observa mudanças de `last_updated` / estado da entidade configurada no `hass` e busca os dados atualizados via `hass.callWS({ type: "eletropostos/get_stations", ... })`.
- **Filtros rápidos (chips combináveis):**
  - Conectores (`CCS2`, `Tipo 2`, `CHAdeMO`, `GB/T` — exibe dinamicamente os chips relevantes ou os principais do Brasil, com `Todos` limpando filtros).
  - Tipo de carga (`Rápido DC`).
  - Condição (`Operacional`, `Grátis`).
  - Ordenação alternável entre **Mais próximo (distância)** e **Maior potência (kW)**.
- **Modo Mapa:** alterna a área de resultados para um mapa interativo mostrando a posição de referência (pino azul) e os eletropostos filtrados (verde = DC rápido, âmbar/azul = AC, cinza = não operacional), com popup contendo nome, conectores e botões Google Maps / Waze.
- **Botão Atualizar:** chama `button.press` (ou `eletropostos.refresh`) com feedback visual de carregamento (`spinner`).
- **Internacionalização no cartão (`pt-BR` / `en`):** detecta `hass.language` (usa `pt-BR` quando inicia com `pt`, caso contrário `en`), traduz rótulos de filtros, categorias de conectores (`Tipo 2` / `Type 2`), status (`Operacional` / `Operational`), tempos relativos e formatação numérica (`Intl.NumberFormat`).
- **Estados vazios e erro:** mensagens claras (no idioma ativo) quando nenhum eletroposto atende aos filtros selecionados (com botão "Limpar filtros"), quando não há estações no raio, quando está usando fallback para `zone.home` (`using_fallback: true`) ou quando exibe dados em cache após falha temporária da API (`is_stale: true`).

---

## 7. O que Fica a Cargo do Implementador

- Detalhes finos de espaçamento, ícones MDI e paleta de cores das badges (desde que respeitem variáveis CSS do tema claro/escuro do Home Assistant).
- Paginação inicial padrão do cartão (sugestão: 5 ou 8 itens com botão "Mostrar mais").
- Estrutura interna dos helpers de cálculo Haversine e formatação de strings de endereço.
- Detalhes de fixtures/mocks dos testes unitários.
- Caso o bundling local de Leaflet apresente excesso de peso ou complexidade de CSP no shadow DOM do HA, o implementador pode avaliar o carregamento isolado de Leaflet dentro do ShadowRoot (com CSS injetado) ou confirmar a melhor técnica compatível com Shadow DOM no Home Assistant.

---

## 8. Estratégia de Verificação e Testes

- **Testes unitários em Python (`pytest`):**
  - Parsing de payloads reais/variados do Open Charge Map (campos nulos, múltiplos conectores, classificação DC rápida, detecção de gratuito, cálculo Haversine e ordenação).
  - Lógica do coordenador: debounce de distância (`< min_distance_m` não consulta, `>= min_distance_m` consulta), cooldown de 60 s + trailing refresh, fallback para `zone.home` quando `device_tracker` não tem coordenadas, tratamento de erros 401/429/timeout.
  - Fluxo de configuração (`ConfigFlow` e `OptionsFlow`) e comando WebSocket (`eletropostos/get_stations`).
  - Ciclo de vida das entidades `sensor`, `button` e `geo_location` (adição, atualização e `force_remove=True` quando sai do raio).
- **Validação estrutural:** JSON válido em `manifest.json`, `hacs.json`, `strings.json`, `translations/*.json`, e validação sintática/unitária da lógica de filtragem do cartão JS.
