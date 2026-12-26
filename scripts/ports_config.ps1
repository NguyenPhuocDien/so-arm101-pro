# ==============================================================================
# SO-ARM101 Pro - COM Port Configuration (Da xac thuc phan cung that)
# ==============================================================================
# Ket qua do gan nhat 2026-12-25 17:18-17:21 (data/rs4_autotest_COM*.json):
#   - COM13 (SN=5CE7002881) : Follower duy nhat   [11.85V - NGUON 12V DC]
#   - COM11 (SN=5CE7001680) : Leader #1 (mac dinh)[ 4.87V - NGUON  5V DC]
#   - COM12 (SN=5CE7002768) : Leader #2 (du phong)[ 4.90V - NGUON  5V DC]
#
# CANH BAO: TUYET DOI KHONG CAM NGUON 12V VAO COM11 / COM12 (LEADER)!
#
# TRUOC KHI CAM NGUON: phai tu kiem tra nhan tren tung tay va dien ap ghi tren
# tung bo nguon. Mot lan do truoc do trong cung ngay ghi NGUOC LAI (COM11 = 11.9V,
# COM13 = 4.9V), nen bo mach hoac bo nguon co the da bi doi cho. Khong duoc chi
# dua vao so COM trong file nay de quyet dinh cam 12V vao tay nao.
# ==============================================================================

# Gia tri du phong. Neu doc duoc mcp_server\config.json (Web UI "Luu cau hinh"
# ghi vao do) thi cong COM trong config.json duoc uu tien.
$FOLLOWER_PORT = "COM13"   # Tay Follower (12V DC)
$LEADER_PORT   = "COM11"   # Tay Leader dang dung (5V DC)
$LEADER_2_PORT = "COM12"   # Tay Leader thu 2 (5V DC)

$portsConfigJson = Join-Path $PSScriptRoot "..\mcp_server\config.json"
if (Test-Path $portsConfigJson) {
    $portsConfig = Get-Content -Raw -Encoding UTF8 $portsConfigJson | ConvertFrom-Json
    if ($portsConfig.pair.follower.port) { $FOLLOWER_PORT = $portsConfig.pair.follower.port }
    if ($portsConfig.pair.leader.port)   { $LEADER_PORT   = $portsConfig.pair.leader.port }
    if ($portsConfig.spare_leader.port)  { $LEADER_2_PORT = $portsConfig.spare_leader.port }
}

$FOLLOWER_ID   = "so101_follower"
$LEADER_ID     = "so101_leader"

# Bien tuong thich script mo rong
$LEFT_FOLLOWER_PORT   = $FOLLOWER_PORT
$LEFT_LEADER_PORT     = $LEADER_PORT
$RIGHT_FOLLOWER_PORT  = "COM_REPLACE_RF"
$RIGHT_LEADER_PORT    = $LEADER_2_PORT
$BIMANUAL_FOLLOWER_ID = "bimanual_follower"
$BIMANUAL_LEADER_ID   = "bimanual_leader"
