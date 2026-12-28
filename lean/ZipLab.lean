import ZipLab.Huffman
import ZipLab.Prefix
import ZipLab.LZ77

-- Lệnh dưới đây in các tiên đề mà mỗi định lý dựa vào. Nếu còn chỗ chưa chứng minh,
-- Lean sẽ liệt kê `sorryAx`.
#print axioms ZipLab.Huffman.huffman_optimal
#print axioms ZipLab.Prefix.kraft
#print axioms ZipLab.Prefix.Code.decode_encode
#print axioms ZipLab.Prefix.Code.table_prefixFree
#print axioms ZipLab.Prefix.canon_valid
#print axioms ZipLab.LZ77.decode_correct
