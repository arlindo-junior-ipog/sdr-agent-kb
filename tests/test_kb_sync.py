import math,tempfile,unittest
from pathlib import Path
from kb_runtime.convert import modalidades,carga
from kb_runtime.sync import chunks_por_secao,validate_entry,read_documents

class KnowledgeBaseTests(unittest.TestCase):
    def test_both_modalities_in_either_order(self):
        self.assertEqual(modalidades('- **Modalidade:** Presencial | On-line e Ao Vivo'),['Presencial','Ao vivo online'])
        self.assertEqual(modalidades('- **Modalidade:** On-line e Ao Vivo | Presencial'),['Ao vivo online','Presencial'])
    def test_hybrid_is_a_distinct_modality(self):
        self.assertEqual(modalidades('- **Modalidade:** Híbrido (aulas presenciais e on-line ao vivo)'),['Híbrido'])
    def test_distinct_workloads_survive_conversion(self):
        self.assertEqual(carga('- **Carga horária:** 20 horas | 32 horas'),'20 h | 32 h')
    def test_vector_count_and_dimensions(self):
        with self.assertRaises(ValueError):validate_entry({'chunks':[('Ficha','a')],'vectors':[]})
        with self.assertRaises(ValueError):validate_entry({'chunks':[('Ficha','a')],'vectors':[[1.0]*384]})
        with self.assertRaises(ValueError):validate_entry({'chunks':[('Ficha','a')],'vectors':[[math.nan]*768]})
        validate_entry({'chunks':[('Ficha','a')],'vectors':[[1.0]+[0.0]*767]})
    def test_sections_keep_course_context(self):
        result=chunks_por_secao('Curso X','# Curso X\n\n## Ficha técnica\n40 horas\n\n## Público\nGestores')
        self.assertEqual([s for s,t in result],['# Curso X','Ficha técnica','Público'])
        self.assertIn('Curso X — Ficha técnica\n40 horas',result[1][1])
    def test_duplicate_ids_are_rejected(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'produtos').mkdir()
            doc="---\nid_crm: '326'\nnivel: Pos\nnome: Teste\nmodalidades: [Presencial]\natualizado_em: '2026-12-15'\ndono: comercial\n---\n# Teste\n"+'Texto curricular. '*30
            (root/'produtos/a.md').write_text(doc,encoding='utf8');(root/'produtos/b.md').write_text(doc,encoding='utf8')
            with self.assertRaises(ValueError):read_documents(root)

if __name__=='__main__':unittest.main()
