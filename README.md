# Previsão PR — @previsaopr

Reels automáticos de previsão do tempo no Paraná: **Bira do Tempo** às
06:00 com a previsão de hoje e **Bia** às 18:00 com a de
amanhã (hora local, UTC-3; 06:00 e 18:00 em Brasília).

Gerado de `pabloramoa-dev/previsao-modelo` por `scripts/novo_estado.py`. Motor, personagens,
vozes e testes são os do modelo; o que é deste canal está em `config/estado.yaml` e
`config/locais.yaml`. Correção no motor se faz no modelo e se propaga.

Dados: [MET Norway](https://api.met.no) (licença CC BY 4.0, crédito em toda legenda).

## Quadro das seis regiões

| Região | Município | Alternativas no rodízio |
| --- | --- | --- |
| Curitiba | Curitiba | São José dos Pinhais, Colombo |
| Litoral | Paranaguá | Matinhos, Guaratuba |
| Campos Gerais | Ponta Grossa | Castro, Telêmaco Borba |
| Norte | Londrina | Apucarana, Cornélio Procópio |
| Noroeste | Maringá | Umuarama, Paranavaí |
| Oeste | Cascavel | Foz do Iguaçu, Toledo |

## Colocar no ar

1. Settings → Actions → General → Workflow permissions: **Read and write**.
2. Settings → Secrets and variables → Actions → **Variables**:
   `AUTOMATION_ENABLED=false`, `EXPECTED_IG_USERNAME=previsaopr`, `META_GRAPH_VERSION=v26.0`.
3. Rodar **CI**, **Coletar dados (sem publicação)** e **Validar estúdio HyperFrames**;
   assistir aos dois MP4 (nomes, preposições, cenário, sigla).
4. Conta @previsaopr profissional e app da Meta com API do Instagram com login
   unificado (escopos `instagram_basic` e `instagram_content_publish`).
5. **Secrets**: `IG_USER_ID` e `IG_ACCESS_TOKEN`.
6. O envio padrão usa os bytes do MP4 diretamente na Meta. Para homologar sem publicar, use **Reel manual** com fonte `live` e marque `validar_upload`. Se preferir hospedar o MP4 via HTTPS, use um bucket S3 dedicado. Configure `REEL_S3_BUCKET`, `REEL_S3_REGION`,
   `REEL_S3_ACCESS_KEY_ID` e `REEL_S3_SECRET_ACCESS_KEY` (as duas últimas em Secrets).
   O bucket deve servir `s3:GetObject` anônimo somente sob `previsaopr/*`,
   sem listagem pública e sem ACL pública. Restrinja o principal do runner a
   enviar e marcar objetos sob esse prefixo. A regra Lifecycle deve expirar
   objetos do prefixo com a tag `publication=confirmed` após sete dias da
   criação. Objetos pendentes ficam sem a tag e exigem conciliação antes da remoção.
7. **Health — conexão com a Meta** → `verified` com @previsaopr.
8. **Reel manual** sem publicar → revisar → com publicar → conferir no perfil.
9. O diagnóstico semanal verifica o token de usuário do sistema do login unificado. O token foi configurado sem expiração. Se for revogado na Meta, reconecte a conta e substitua o Secret.
10. `AUTOMATION_ENABLED=true`.
11. cron-job.org, fuso `America/Sao_Paulo`, POST
    `https://api.github.com/repos/pabloramoa-dev/previsao-pr/dispatches`:
    `{"event_type":"reel_manha"}` às 05:35 e `{"event_type":"reel_noite"}` às 17:35.
   Envie `Content-Type: application/json` e autentique com token fine-grained
   restrito a este repositório e permissão Contents: write. Confira HTTP 204.
   As reservas do Actions estão configuradas para 05:35, 06:25, 07:25, 17:35, 18:25 e 19:25.
   A publicação manual de teste deve ser disparada separadamente, com autorização
   explícita e dados ao vivo.


## Plantão diário de tempo severo — 14h de Brasília

Workflow: `.github/workflows/alerta_14h.yml`. A consulta é agendada diariamente para 17:00 UTC (14:00 BRT), com testes e checagem de 10 localidades reais do canal. Não confunda a hora do disparo com a hora prevista para a tempestade.

Fontes: INMET (aviso CAP válido com emissor oficial, status, município/UF, validade e URL verificados), consulta contextual à Defesa Civil, ICON Seamless e GFS Seamless via Open-Meteo. O monitor compara os dois modelos em janelas de 24 horas, bloqueia dados incompletos e trata aviso oficial não confirmado pelos dois modelos como **aviso do INMET**, jamais como concordância numérica.

Limites do plantão: precipitação de 20 mm/h, 30 mm/3h, 50 mm/24h; rajadas de 60 km/h ou mais; temporal WMO 95/96/99; granizo somente WMO 96/99 ou aviso oficial. O risco **não é ocorrência certa**. Com fonte INMET indisponível ou consulta vencida, não há publicação.

Se houver risco corroborado, ou aviso oficial válido para a área consultada, o workflow pode renderizar um Reel com o estúdio e as vozes originais do próprio canal e encaminhar Reel e Story à Meta, com recibos separados para não duplicar. Sem risco ou com validação incompleta, não publica. Para verificar manualmente sem postar, use **Run workflow** com `dry_run=true` (padrão); `dry_run=false` autoriza o mesmo fluxo de publicação, somente quando a validação tiver aprovado o alerta. Alterações no GitHub fazem apenas consulta e não publicam.

Relatórios, recibos e MP4 de cada execução ficam no artifact da execução por 3 dias. O histórico de publicações confirmadas fica em `data/alertas_14h_publicados.json`.


## Rodízio estadual e narração do quadro

Desde 20/12/2026, os **399 municípios do Paraná** integram o rodízio.
O agrupamento usa as seis regiões geográficas intermediárias do IBGE:
Curitiba (45 municípios), Ponta Grossa (26), Londrina (94), Maringá (115),
Cascavel (100) e Guarapuava (19). São regiões de cobertura, não apenas as
seis cidades que lhes dão nome. O Litoral, o Sudoeste e o Centro-Sul estão
incluídos nesses grupos oficiais.

- Uma cidade por região aparece no quadro, com mínima e máxima narradas.
- A cada dia local, avança uma posição em cada lista; manhã e noite usam
  a mesma seleção diária, com a previsão correspondente ao turno.
- A coleta consulta a titular e duas reservas de cada região (18 pontos),
  usando a mesma ordem do quadro. Se a titular não tiver dados, usa a reserva
  com dados reais; nunca empresta a previsão de outra cidade.
- Com dados disponíveis, todos os municípios aparecem em até 115 dias.
  Regiões menores reiniciam seu ciclo antes; falhas de dados podem adiar
  a aparição de um município. O ciclo é determinístico e não avança ao repetir
  uma execução no mesmo dia.
- Os conselhos de beber água e levar guarda-chuva foram retirados do boletim.
  O vídeo pode chegar a 120 segundos, com espaço para detalhar o quadro.

Fontes do cadastro:
[API de Localidades do IBGE](https://servicodados.ibge.gov.br/api/v1/localidades/estados/41/municipios)
e [coordenadas das sedes municipais, licença MIT](https://github.com/kelvins/municipios-brasileiros/blob/main/csv/municipios.csv).
O CI confere a inclusão de todos os municípios, sem duplicação, e simula
um ciclo completo comparando as cidades coletadas, exibidas e narradas.
