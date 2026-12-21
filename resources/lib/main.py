# -*- coding: utf-8 -*-
"""
Plugin of the Sportschau app: builds the Kodi listings

Modes (url parameter 'mode'):
    none        main menu (categories)
    A           category (urlB64): subcategories and videos
    B           subcategory (urlB64): videos
    clearCache  delete the cache (button in the settings)
    download    load a video into the download folder (context menu)

SPDX-License-Identifier: MIT
"""
from ckfw import utils as pyUtils
from ckfw import kodiUi as KodiUI
from ckfw.kodi import Kodi
from . import dpSportschau as dps


class Main(Kodi):
    """ The plugin: one instance per Kodi process (ckfw Singleton) """

    def __init__(self):
        super(Main, self).__init__()
        self.logger = self.createLogger('Main')

    def run(self):
        """ Handles one plugin call according to the parameter 'mode' """
        mode = self.getParameters('mode')
        self.logger.info('Run Plugin with Parameters {}', self.getParameters())
        if mode == 'clearCache':
            self.clearCache()
            return
        if mode == self.DOWNLOAD_MODE:
            self.runDownload()
            return
        mmUI = KodiUI.KodiUI(self)
        if mode == 'A':
            href = self.getParameters('urlB64')
            self.genSub(mmUI, dps.DpSportschau(self).getSub(pyUtils.b64decode(href)))
        elif mode == 'B':
            href = self.getParameters('urlB64')
            self.genSub(mmUI, dps.DpSportschau(self).getPage(pyUtils.b64decode(href)))
        else:
            self.genMenu(mmUI, dps.DpSportschau(self).getRoot())

    def clearCache(self):
        """ Delete the cache and tell the user (no listing: called by RunPlugin) """
        dps.DpSportschau(self).clearCache()
        self.showNotification(30012, 30011)

    ##########

    def _folderUrl(self, pMode, pHref):
        """ Plugin url of a folder, None without href """
        if not pHref:
            return None
        return self.generateUrl({
            'mode': pMode,
            'urlB64': pyUtils.b64encode(pHref)
            })

    def genMenu(self, pUI, pData):
        """ A folder (mode A) for each category; categories without link are skipped """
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
        """
        Videos (type 'P') as playable items, the other entries as folders (mode B).
        Entries with the same name are shown once (the first one).
        """
        uData = pyUtils.makeDictUnique(pData)
        for element in uData:
            #
            name = element['name'] or ''
            if element.get('topTitle'):
                name = u'({}) {}'.format(element['topTitle'], name)
            if element['type'] == 'P':
                pUI.addListItem(
                    pTitle=name,
                    pUrl=element['href'],
                    pPlot=element['description'],
                    pIcon=element['image'],
                    pAired=element['pubDate'],
                    pDuration=element['duration'],
                    pContextMenu=self.downloadContextMenu(element['name'], element['href'])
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
