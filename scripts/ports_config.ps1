# ==============================================================================
# SO-ARM101 Pro — COM Port Configuration (Da xac thuc phan cung that)
# ==============================================================================
# He thong cua ban co 3 canh tay (tat ca deu da co san ID 1..6):
#   - COM11 (SN=5CE7001680) : Follower duy nhat  [11.9V - NGUON 12V DC]
#   - COM13 (SN=5CE7002881) : Leader #1 (mac dinh)[ 4.9V - NGUON  5V DC]
#   - COM12 (SN=5CE7002768) : Leader #2 (du phong)[ 4.9V - NGUON  5V DC]
#
# CANH BAO: TUYET DOI KHONG CAM NGUON 12V VAO COM12 / COM13 (LEADER)!
# ==============================================================================

$FOLLOWER_PORT = "COM11"   # Tay Follower (12V DC)
$LEADER_PORT   = "COM13"   # Tay Leader dang dung (doi sang "COM12" neu dung tay Leader kia)
$LEADER_2_PORT = "COM12"   # Tay Leader thu 2

$FOLLOWER_ID   = "so101_follower"
$LEADER_ID     = "so101_leader"

# Bien tuong thich script mo rong
$LEFT_FOLLOWER_PORT   = $FOLLOWER_PORT
$LEFT_LEADER_PORT     = $LEADER_PORT
$RIGHT_FOLLOWER_PORT  = "COM_REPLACE_RF"
$RIGHT_LEADER_PORT    = $LEADER_2_PORT
$BIMANUAL_FOLLOWER_ID = "bimanual_follower"
$BIMANUAL_LEADER_ID   = "bimanual_leader"
