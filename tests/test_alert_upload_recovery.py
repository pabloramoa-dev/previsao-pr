import unittest
from tools.publicar_alerta_14h import recover_container

class Recovery(unittest.TestCase):
    def test_incomplete_legacy_upload_is_replaced(self):
        rec={'REELS_container':'123'}
        recover_container(rec,'REELS','IN_PROGRESS')
        self.assertNotIn('REELS_container',rec)

    def test_ambiguous_publish_is_preserved(self):
        rec={'REELS_container':'123','REELS_publish_attempted':True}
        recover_container(rec,'REELS','IN_PROGRESS')
        self.assertEqual(rec['REELS_container'],'123')

    def test_published_is_never_replaced(self):
        rec={'REELS_container':'123'}
        recover_container(rec,'REELS','PUBLISHED')
        self.assertTrue(rec['REELS'])

    def test_url_processing_is_preserved(self):
        rec={'REELS_container':'123','REELS_url':'https://github.com/video'}
        recover_container(rec,'REELS','IN_PROGRESS')
        self.assertEqual(rec['REELS_container'],'123')

    def test_expired_container_is_replaced(self):
        rec={'REELS_container':'123','REELS_url':'https://github.com/video'}
        recover_container(rec,'REELS','EXPIRED')
        self.assertEqual(rec,{})
