# -*- coding: utf-8 -*-
"""
The main addon module

SPDX-License-Identifier: MIT

"""
from ckfw import utils as pyUtils
from ckfw import kodiUi as KodiUI
from ckfw.kodi import Kodi
from . import dpSportschau as dps

#


class Main(Kodi):

    def __init__(self):
        super(Main, self).__init__()
        self.logger = self.createLogger('Main')

    def run(self):
        #
        mode = self.getParameters('mode')
        self.logger.info('Run Plugin with Parameters {}', self.getParameters())
        mmUI = KodiUI.KodiUI(self)
        if mode == 'A':
            href = self.getParameters('urlB64')
            self.genSub(mmUI, dps.DpSportschau(self).getSub(pyUtils.b64decode(href)))
        elif mode == 'B':
            href = self.getParameters('urlB64')
            self.genSub(mmUI, dps.DpSportschau(self).getPage(pyUtils.b64decode(href)))
        else:
            self.genMenu(mmUI, dps.DpSportschau(self).getRoot())

    ##########

    def _folderUrl(self, pMode, pHref):
        """ Plugin url of a folder, None (and a log line) without href """
        if not pHref:
            return None
        return pyUtils.build_url({
            'mode': pMode,
            'urlB64': pyUtils.b64encode(pHref)
            })

    def genMenu(self, pUI, pData):
        for element in pData:
            #
            self.logger.debug('genMenu {}', element)
            targetUrl = self._folderUrl('A', element['href'])
            if targetUrl is None:
                self.logger.info('genMenu skipped (no href) {}', element['name'])
                continue
            pUI.addDirectoryItem(
                pTitle=element['name'],
                pUrl=targetUrl
            )
        #
        pUI.render()

    def genSub(self, pUI, pData):
        uData = pyUtils.makeDictUnique(pData)
        for element in uData:
            #
            name = element['name']
            if element.get('topTitle'):
                name = "(" + element["topTitle"] + ") " + name
            if element['type'] == 'P':
                pUI.addListItem(
                    pTitle=name,
                    pUrl=element['href'],
                    pPlot=element['description'],
                    pIcon=element['image'],
                    pAired=element['pubDate'],
                    pDuration=element['duration']
                )
            else:
                targetUrl = self._folderUrl('B', element['href'])
                if targetUrl is None:
                    self.logger.info('genSub skipped (no href) {}', name)
                    continue
                pUI.addDirectoryItem(
                    pTitle=name,
                    pUrl=targetUrl
                )
        #
        pUI.render()
