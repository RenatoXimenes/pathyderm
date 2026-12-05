import re

text = "A política diz que [id_doc:12|pag:2] férias existem. E também [id_doc:abc]. O documento [id_doc:123|ln:33-40] é legal."
matches = re.findall(r"\[id_doc:([^|\]]+)", text)
print("IDs encontrados:", matches)
