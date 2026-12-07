"""Présentation des états déjà consultés : aucun calcul métier ni changement de statut."""

from rest_framework.decorators import action
from core.viewsets import MetierModelViewSet, MetierViewSet
import io
import re
import math
from pathlib import Path
from datetime import datetime
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from core.auth import assert_acces_societe
from core.models import Societe
from apps.rh.views import ident
from core.views import _societe_param

TEAL='176B61'; NAVY='183342'; GRAY='61717C'
# Gabarit « FC » (modèles carburant de la direction) : bandes de section gris
# foncé à texte blanc, cellules de libellés gris clair, filets fins.
INK='585858'; LABEL='EDEDED'; FOND='F7F7F7'
# Colonnes de montants : toujours deux décimales, même pour un entier.
EST_MONTANT=re.compile(r'montant|prix|p\.u\.|total|solde|débit|crédit|cump|valeur|coût|cout|\bnet\b|brut|base|\bht\b|\bttc\b|usd|cdf',re.I)


def texte(v,limite=20000):
    if not isinstance(v,(str,int,float)) or isinstance(v,bool): raise ValidationError('Texte de document invalide.')
    if isinstance(v,float) and not math.isfinite(v): raise ValidationError('Nombre non fini.')
    s=str(v)
    if len(s)>limite or any(ord(c)<32 and c not in '\n\r\t' for c in s): raise ValidationError('Texte trop long ou caractère non imprimable.')
    return s


def normaliser(p):
    if not isinstance(p,dict): raise ValidationError('Document invalide.')
    titre=texte(p.get('titre','Document'),250);sous=texte(p.get('sous_titre',''),2000)
    reference=texte(p.get('reference',''),120)
    blocks=p.get('blocs')
    if not isinstance(blocks,list) or not 1<=len(blocks)<=500: raise ValidationError('Document vide ou trop volumineux.')
    out=[];nb=0
    for b in blocks:
        if not isinstance(b,dict): raise ValidationError('Bloc invalide.')
        kind=b.get('type')
        if kind=='table':
            cols=b.get('colonnes',[]);rows=b.get('lignes',[])
            if not isinstance(cols,list) or not 1<=len(cols)<=24 or not isinstance(rows,list): raise ValidationError('Tableau invalide : maximum 24 colonnes.')
            nb+=len(rows)*len(cols)
            if nb>100000: raise ValidationError('Export trop volumineux. Réduisez la période ou les filtres.')
            if any(not isinstance(r,list) or len(r)!=len(cols) for r in rows): raise ValidationError('Colonnes incohérentes.')
            for r in rows:
                for v in r: texte(v if v is not None else '')
            table={'type':'table','colonnes':[texte(c,250) for c in cols],
                'lignes':[[v if isinstance(v,(int,float)) and not isinstance(v,bool) else texte(v if v is not None else '') for v in r] for r in rows]}
            groupes=b.get('entetes_groupes')
            if groupes is not None:
                # En-têtes à deux niveaux (style desktop) : [[titre, nb_colonnes], …]
                if not isinstance(groupes,list) or not groupes: raise ValidationError('entetes_groupes invalide.')
                propres=[]
                for g in groupes:
                    if not isinstance(g,(list,tuple)) or len(g)!=2: raise ValidationError('entetes_groupes invalide.')
                    try: span=int(g[1])
                    except (TypeError,ValueError): raise ValidationError('entetes_groupes invalide.')
                    if span<1: raise ValidationError('entetes_groupes invalide.')
                    propres.append([texte(g[0],250),span])
                if sum(s for _,s in propres)!=len(cols): raise ValidationError("Les groupes d'en-tête doivent couvrir exactement toutes les colonnes.")
                table['entetes_groupes']=propres
            out.append(table)
        elif kind=='infos':
            # Cartouches côte à côte (émetteur / destinataire / références…).
            secs=b.get('sections',[])
            if not isinstance(secs,list) or not 1<=len(secs)<=3: raise ValidationError('Bloc infos invalide : 1 à 3 sections.')
            propres=[]
            for s in secs:
                if not isinstance(s,dict): raise ValidationError('Bloc infos invalide.')
                lignes=s.get('lignes',[])
                if not isinstance(lignes,list) or len(lignes)>12: raise ValidationError('Bloc infos invalide : 12 lignes maximum.')
                propres.append({'titre':texte(s.get('titre',''),120),'lignes':[texte(x,300) for x in lignes if str(x).strip()]})
            out.append({'type':'infos','sections':propres})
        elif kind in ['texte','titre','total','signatures']:
            out.append({'type':kind,'texte':texte(b.get('texte',''))})
        else: raise ValidationError('Type de bloc non autorisé.')
    return {'titre':titre,'sous_titre':sous,'reference':reference,'blocs':out,'paysage':any(b['type']=='table' and len(b['colonnes'])>7 for b in out)}


def identite(s):
    return {'nom':s.nom,'code':s.code,'ville':s.ville or '',
            'references':' · '.join(f'{label} : {v}' for label,v in [('RCCM',s.rccm),('ID. NAT.',s.id_nat),('NIF',s.nif)] if v)}


def pdf(spec,soc):
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    def couleur(v): return colors.HexColor("#"+v)
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_LEFT,TA_RIGHT,TA_CENTER
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab import __file__ as reportlab_file
    fonts=Path(reportlab_file).parent/'fonts'
    if 'Edition' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Edition',str(fonts/'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('EditionBold',str(fonts/'VeraBd.ttf')))
    if 'STSong-Light' not in pdfmetrics.getRegisteredFontNames():
        # Police CJK incluse dans reportlab (CID Adobe) : rend le chinois des
        # documents bilingues (RPE fran\u00e7ais/\u4e2d\u6587) sans fichier TTF embarqu\u00e9.
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    _cjk=re.compile(r'([\u3000-\u303f\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\u00b7]*'
                    r'[\u4e00-\u9fff]+[\u3000-\u303f\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]*)')
    def clean(v):
        s=escape(str(v).replace('\u202f',' ').replace('\u00a0',' ')).replace('\n','<br/>')
        # Les passages chinois basculent sur la police CJK, le reste garde Vera.
        return _cjk.sub(r'<font name="STSong-Light">\1</font>',s)
    size=landscape(A4) if spec['paysage'] else A4
    output=io.BytesIO();width=size[0]-80
    normal=ParagraphStyle('Normal',fontName='Edition',fontSize=9,leading=13,textColor=couleur(NAVY),spaceAfter=7,splitLongWords=True)
    bold=ParagraphStyle('Titre',parent=normal,fontName='EditionBold',fontSize=11,leading=15,spaceBefore=10,spaceAfter=8)
    title=ParagraphStyle('GrandTitre',parent=bold,fontSize=20,leading=25,spaceBefore=0,spaceAfter=10)
    cell=ParagraphStyle('Cellule',parent=normal,fontSize=8,leading=11,spaceAfter=0)
    right=ParagraphStyle('Nombre',parent=cell,alignment=TA_RIGHT)
    cell_bold=ParagraphStyle('CelluleTotal',parent=cell,fontName='EditionBold',textColor=couleur(NAVY))
    right_bold=ParagraphStyle('NombreTotal',parent=cell_bold,alignment=TA_RIGHT)
    th=ParagraphStyle('Entete',parent=cell,fontName='EditionBold',textColor=colors.white)
    total=ParagraphStyle('Total',parent=bold,textColor=couleur(TEAL),alignment=TA_RIGHT)
    def p(v,style=normal): return Paragraph(clean(v),style)
    doc=SimpleDocTemplate(output,pagesize=size,rightMargin=40,leftMargin=40,topMargin=106,bottomMargin=54,
        title=spec['titre'],author=soc['nom'],pageCompression=1)
    def page(c,d):
        c.saveState();w,h=size
        # Bande d'identité sur toute la largeur, accent teal fin dessous.
        c.setFillColor(couleur(INK));c.rect(0,h-10,w,10,fill=1,stroke=0)
        c.setFillColor(couleur(TEAL));c.rect(0,h-13,w,3,fill=1,stroke=0)
        # Emblème Kilima 360 : la colline dans son anneau, à gauche du nom.
        cx,cy,k=52,h-59,0.3056
        c.setStrokeColor(couleur(TEAL));c.setLineWidth(2.4)
        c.arc(cx-11,cy-11,cx+11,cy+11,90,-255)
        c.setFillColor(couleur(TEAL));c.circle(cx,cy+11,1.6,fill=1,stroke=0)
        colline=c.beginPath()
        for ix,(px,py) in enumerate([(29,68),(44,40),(52,51),(61,36),(75,68)]):
            (colline.moveTo if ix==0 else colline.lineTo)(cx+(px-50)*k,cy-(py-50)*k)
        colline.close();c.setFillColor(couleur(NAVY));c.drawPath(colline,fill=1,stroke=0)
        company=p(soc['nom'],ParagraphStyle('Société',parent=bold,fontSize=14,leading=17,spaceBefore=0))
        _,ch=company.wrap(w-230,42);company.drawOn(c,72,h-46-ch)
        c.setFont('Edition',8);c.setFillColor(couleur(GRAY))
        if soc['ville']: c.drawString(72,h-74,soc['ville'][:60])
        c.drawRightString(w-40,h-48,'Édité le '+datetime.now().strftime('%d/%m/%Y à %H:%M'))
        if spec.get('reference'):
            c.setFillColor(couleur(NAVY));c.setFont('EditionBold',9);c.drawRightString(w-40,h-62,spec['reference'][:48])
        c.setStrokeColor(couleur('DCE5E5'));c.line(40,h-92,w-40,h-92)
        c.line(40,40,w-40,40)
        foot=p(soc['references'] or soc['nom'],ParagraphStyle('Footer',parent=normal,fontSize=6.5,leading=9))
        _,fh=foot.wrap(w-150,28);foot.drawOn(c,40,32-fh)
        c.setFont('Edition',7);c.drawRightString(w-40,23,f'Page {d.page}')
        c.setFont('Edition',6.5);c.drawCentredString(w/2,23,'Kilima 360');c.restoreState()
    # Titre du document : bande sombre pleine largeur, texte blanc centré —
    # le style des modèles FC de la direction.
    bande_titre=ParagraphStyle('BandeTitre',parent=bold,fontName='EditionBold',fontSize=13.5,leading=17,
        textColor=colors.white,alignment=TA_CENTER,spaceBefore=0,spaceAfter=0)
    tt=Table([[p(spec['titre'].upper(),bande_titre)]],colWidths=[width])
    tt.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),couleur(INK)),
        ('LEFTPADDING',(0,0),(-1,-1),16),('RIGHTPADDING',(0,0),(-1,-1),16),
        ('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]))
    story=[tt]
    if spec['sous_titre']:
        story.append(Spacer(1,6))
        story.append(p(spec['sous_titre'],ParagraphStyle('SousTitre',parent=normal,alignment=TA_CENTER,textColor=couleur(GRAY))))
    story.append(Spacer(1,8))
    for b in spec['blocs']:
        if b['type']=='table':
            cols=b['colonnes'];n=len(cols)
            groupes=b.get('entetes_groupes')
            def affiche(v,col=''):
                if isinstance(v,(int,float)):
                    # Quantités et taux entiers sans décimales (3 et non 3,00) ;
                    # les colonnes de montants gardent toujours 2 décimales.
                    if float(v).is_integer() and not EST_MONTANT.search(str(col)):
                        return format(int(v),',d').replace(',',' ')
                    precision=max(2,min(8,-Decimal(str(v)).as_tuple().exponent))
                    return format(v,f',.{precision}f').replace(',',' ').replace('.',',')
                return str(v)
            # ── Largeurs calibrées sur le CONTENU réel ──────────────────
            # Jamais couper un nombre ni un mot d'en-tête ; seules les
            # colonnes de texte long peuvent replier (plafond raisonnable).
            def _mesure(s,font,size):
                s=str(s)
                cjk=len(_cjk.findall(s) and ''.join(_cjk.findall(s)) or '')
                return pdfmetrics.stringWidth(_cjk.sub('',s),font,size)+cjk*size
            est_nombre=re.compile(r'^[-+\d\s.,%]*[\d%][-+\d\s.,%]*(?: USD| CDF| \$|h| h| j)?$')
            pad=11 if n>8 else 15
            tete_need=[0.0]*n;num_need=[0.0]*n;txt_need=[0.0]*n
            for i,c in enumerate(cols):
                for mot in re.split(r'[\s/]+',str(c)):
                    tete_need[i]=max(tete_need[i],_mesure(mot,'EditionBold',8))
            for r in b['lignes']:
                for i,v in enumerate(r):
                    s=affiche(v,cols[i]).strip()
                    if not s: continue
                    wv=_mesure(s,'EditionBold',8)
                    if est_nombre.match(s):
                        num_need[i]=max(num_need[i],wv)
                    else:
                        txt_need[i]=max(txt_need[i],wv)
            need=[];mini=[]
            for i in range(n):
                need.append(max(tete_need[i],num_need[i],min(txt_need[i],170),24)+pad)
                mini.append(max(tete_need[i],num_need[i],24)+pad)
            total=sum(need)
            if total<=width:
                widths=[x+(width-total)*x/total for x in need]
            else:
                reducible=[need[i]-mini[i] for i in range(n)]
                surplus=total-width;rtot=sum(reducible)
                if rtot>=surplus and rtot>0:
                    widths=[need[i]-surplus*reducible[i]/rtot for i in range(n)]
                elif sum(mini)<=width:
                    widths=[m+(width-sum(mini))*m/sum(mini) for m in mini]
                else:
                    widths=[m*width/sum(mini) for m in mini]
            thc=ParagraphStyle('EnteteGroupe',parent=th,alignment=TA_CENTER)
            rows=[]
            if groupes:
                ligne=[]
                for titre,span in groupes:
                    ligne.append(p(titre,thc))
                    ligne.extend(['']*(span-1))
                rows.append(ligne)
            rows.append([p(x,th) for x in cols])
            for r in b['lignes']:
                fort=bool(r and re.match(r'^(total|net à payer|résultat|solde)',str(r[0]),re.I))
                rows.append([p(affiche(v,cols[i]),(right_bold if fort else right) if re.fullmatch(r'[-+\d\s.,%]+(?: USD| CDF| \$)?',str(v)) else (cell_bold if fort else cell)) for i,v in enumerate(r)])
            entetes=2 if groupes else 1
            t=Table(rows,colWidths=widths,repeatRows=entetes,hAlign='LEFT',splitByRow=1,splitInRow=1)
            demi=pad/2
            style=[('BACKGROUND',(0,0),(-1,entetes-1),couleur(INK)),
                ('GRID',(0,0),(-1,-1),.4,couleur(INK)),
                ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),demi),('RIGHTPADDING',(0,0),(-1,-1),demi),
                ('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]
            for k,r in enumerate(b['lignes']):
                if r and re.match(r'^(total|net à payer|résultat|solde)',str(r[0]),re.I):
                    style.append(('BACKGROUND',(0,entetes+k),(-1,entetes+k),couleur(LABEL)))
                    # Le libellé s'étend sur les colonnes vides qui le suivent :
                    # pas de petites cases vides quadrillées sur les totaux.
                    j=1
                    while j<len(r) and not str(r[j]).strip(): j+=1
                    if j>1: style.append(('SPAN',(0,entetes+k),(j-1,entetes+k)))
            if groupes:
                j=0
                for titre,span in groupes:
                    if span==1:
                        # Groupe d'une seule colonne : la cellule occupe les deux
                        # lignes d'en-tête (style « Machine » du desktop).
                        style.append(('SPAN',(j,0),(j,1)))
                        style.append(('VALIGN',(j,0),(j,1),'MIDDLE'))
                        rows[1][j]=''
                    else:
                        style.append(('SPAN',(j,0),(j+span-1,0)))
                        style.append(('LINEBELOW',(j,0),(j+span-1,0),.5,colors.white))
                    j+=span
                style.append(('TOPPADDING',(0,0),(-1,1),6))
                style.append(('BOTTOMPADDING',(0,0),(-1,1),6))
            t.setStyle(TableStyle(style))
            story.extend([Spacer(1,7),t,Spacer(1,12)])
        elif b['type']=='infos':
            # Cartouches façon FC : bande de titre gris foncé à texte blanc,
            # corps gris très clair, filet fin tout autour.
            secs=b['sections'];n=len(secs)
            bande=ParagraphStyle('Bande',parent=cell,fontName='EditionBold',fontSize=7.5,
                                 textColor=colors.white,spaceAfter=0)
            colw=(width-(n-1)*10)/n
            ligne=[];largeurs=[]
            for ix,s in enumerate(secs):
                titre_rows=[[p(s['titre'].upper(),bande)]] if s['titre'] else []
                corps=[[p(x,cell)] for x in s['lignes']] or [[p(' ',cell)]]
                ti=Table(titre_rows+corps,colWidths=[colw])
                sous_style=[('VALIGN',(0,0),(-1,-1),'TOP'),
                    ('BOX',(0,0),(-1,-1),.5,couleur(INK)),
                    ('BACKGROUND',(0,len(titre_rows)),(0,-1),couleur(FOND)),
                    ('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),
                    ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]
                if titre_rows:
                    sous_style.append(('BACKGROUND',(0,0),(0,0),couleur(INK)))
                ti.setStyle(TableStyle(sous_style))
                ligne.append(ti);largeurs.append(colw)
                if ix<n-1:
                    ligne.append('');largeurs.append(10)
            it=Table([ligne],colWidths=largeurs,hAlign='LEFT')
            it.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),
                ('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),
                ('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0)]))
            story.extend([Spacer(1,6),it,Spacer(1,10)])
        elif b['type']=='total':
            boite=ParagraphStyle('TotalBoite',parent=bold,textColor=colors.white,
                                 alignment=TA_RIGHT,fontSize=11,leading=15,spaceBefore=0,spaceAfter=0)
            tt=Table([[p(b['texte'],boite)]],colWidths=[min(width,max(width*0.42,220))],hAlign='RIGHT')
            tt.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),couleur(INK)),
                ('LEFTPADDING',(0,0),(-1,-1),14),('RIGHTPADDING',(0,0),(-1,-1),14),
                ('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
            story.append(KeepTogether([Spacer(1,4),tt,Spacer(1,8)]))
        elif b['type']=='signatures':
            # Bloc de visas façon FC : une colonne par rôle, lignes Nom /
            # Signature (espace de signature) / Date et heure, grille fine.
            labels=[t.strip() for t in b['texte'].split('|') if t.strip()] or ['Signature']
            visa=ParagraphStyle('Visa',parent=cell,fontName='EditionBold',fontSize=8.5,leading=12)
            mention=ParagraphStyle('Mention',parent=cell,textColor=couleur(GRAY))
            st=Table([[p(t,visa) for t in labels],
                      [p('Nom :',mention) for _ in labels],
                      [p('Signature :',mention) for _ in labels],
                      [p('Date / heure :',mention) for _ in labels]],
                     colWidths=[width/len(labels)]*len(labels))
            st.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),
                ('BACKGROUND',(0,0),(-1,0),couleur(LABEL)),
                ('GRID',(0,0),(-1,-1),.4,couleur(INK)),
                ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
                ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),
                ('BOTTOMPADDING',(0,2),(-1,2),34)]))
            story.append(KeepTogether([Spacer(1,16),st]))
        else: story.append(p(b['texte'],bold if b['type']=='titre' else total if b['type']=='total' else normal))
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return output.getvalue()


def xlsx(spec,soc):
    # Runtime de l'ERP : exports natifs, sans dépendance à un service externe.
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table,TableStyleInfo
    wb=Workbook();wb.remove(wb.active)
    def aplatir(b):
        if b['type']=='infos':
            return ' · '.join(f"{s['titre']} : {' — '.join(s['lignes'])}" for s in b['sections'])
        return b['texte']
    tables=[b for b in spec['blocs'] if b['type']=='table']
    if not tables: tables=[{'colonnes':['Rubrique','Détail'],'lignes':[[b['type'],aplatir(b)] for b in spec['blocs']]}]
    notes=[aplatir(b) for b in spec['blocs'] if b['type']!='table']
    def textcell(c,v): c.value=str(v);c.data_type='s'
    for ix,b in enumerate(tables,1):
        ws=wb.create_sheet('État' if len(tables)==1 else f'Tableau {ix}');cols=b['colonnes']
        if b.get('entetes_groupes'):
            # Excel : le groupe est préfixé au libellé (« Heures de jour — h:min »).
            fusion=[];j=0
            for titre,span in b['entetes_groupes']:
                for k in range(span):
                    c=cols[j+k]
                    fusion.append(f'{titre} — {c}' if titre and c else titre or c)
                j+=span
            cols=fusion
        n=len(cols);last=get_column_letter(max(2,n))
        for row,value in [(1,soc['nom']),(2,spec['titre'].upper()),(3,spec['sous_titre']),(4,soc['references']),(5,'Édité le '+datetime.now().strftime('%d/%m/%Y à %H:%M'))]:
            ws.merge_cells(f'A{row}:{last}{row}');textcell(ws.cell(row,1),value)
            # Le titre reprend la bande sombre des documents PDF (style FC).
            ws.cell(row,1).font=Font(name='Calibri',size=16 if row==2 else 12 if row==1 else 10,bold=row in [1,2],color='FFFFFF' if row==2 else NAVY)
            if row==2:
                fill=PatternFill('solid',fgColor=INK)
                for j in range(1,max(2,n)+1): ws.cell(row,j).fill=fill
            ws.cell(row,1).alignment=Alignment(wrap_text=True,vertical='center',horizontal='center' if row==2 else 'left');ws.row_dimensions[row].height=34 if row==2 else 27
        for j,c in enumerate(cols,1):
            textcell(ws.cell(7,j),c);ws.cell(7,j).font=Font(name='Calibri',bold=True,color='FFFFFF',size=10)
            ws.cell(7,j).fill=PatternFill('solid',fgColor=INK);ws.cell(7,j).alignment=Alignment(wrap_text=True,vertical='center')
        ws.row_dimensions[7].height=32
        for i,r in enumerate(b['lignes'],8):
            maxlines=1
            for j,v in enumerate(r,1):
                c=ws.cell(i,j);numeric=isinstance(v,(int,float))
                # Only amounts, quantities and rates are converted; identifiers keep leading zeros.
                if not numeric and re.search(r'montant|quantit|qté|qte|prix|p\.u\.|total|solde|débit|crédit|cump|valeur|coût|cout|net|brut|base|cnss|irpp|inpp|onem|\bht\b|\bttc\b|taux|^20\d{2}$',cols[j-1],re.I):
                    clean=str(v).replace('\u202f','').replace('\u00a0','').replace(' ','').replace(',','.')
                    if re.fullmatch(r'-?\d+(\.\d+)?',clean):
                        try:
                            num=Decimal(clean)
                            if num.is_finite() and len(num.as_tuple().digits)<=15: v=float(num);numeric=True
                        except InvalidOperation: pass
                if numeric: c.value=v;c.number_format='#,##0;[Red](#,##0);"–"' if float(v).is_integer() and not EST_MONTANT.search(cols[j-1]) else '#,##0.00######;[Red](#,##0.00######);"–"'
                else: textcell(c,v)
                fort=bool(r and re.match(r'^(total|net à payer|résultat|solde)',str(r[0]),re.I))
                c.font=Font(name='Calibri',size=11,color=NAVY,bold=fort)
                c.alignment=Alignment(horizontal='right' if numeric else 'left',vertical='top',wrap_text=True)
                c.fill=PatternFill('solid',fgColor=LABEL if fort else 'FFFFFF' if i%2==0 else FOND)
                maxlines=max(maxlines,len(str(v))//38+str(v).count('\n')+1)
            ws.row_dimensions[i].height=min(200,max(27,16*maxlines))
        end=7+len(b['lignes'])
        ws.auto_filter.ref=f'A7:{get_column_letter(n)}{max(7,end)}';ws.freeze_panes='A8';ws.sheet_view.showGridLines=False
        for j,c in enumerate(cols,1):
            samples=[str(r[j-1]) for r in b['lignes'][:500]]
            length=max([len(c),*(min(len(v),48) for v in samples)],default=16)
            ws.column_dimensions[get_column_letter(j)].width=max(15,min(50,length+3))
        largeur=sum(ws.column_dimensions[get_column_letter(j)].width for j in range(1,max(2,n)+1))
        ws.row_dimensions[7].height=max(32,max(math.ceil(len(c)/max(8,ws.column_dimensions[get_column_letter(j)].width-3))*14+10 for j,c in enumerate(cols,1)))
        for row in range(1,6):
            lignes=max(1,math.ceil(len(str(ws.cell(row,1).value))/max(12,largeur*.75)))
            ws.row_dimensions[row].height=max(ws.row_dimensions[row].height,lignes*(24 if row==2 else 15))
        cursor=end+3
        for note in notes:
            ws.merge_cells(start_row=cursor,start_column=1,end_row=cursor,end_column=max(2,n));c=ws.cell(cursor,1);textcell(c,note)
            c.font=Font(name='Calibri',size=10,color=GRAY);c.alignment=Alignment(wrap_text=True,vertical='top');ws.row_dimensions[cursor].height=max(30,min(180,len(note)//100*15+30));cursor+=1
        ws.print_title_rows='1:7';ws.print_options.horizontalCentered=True
        ws.page_setup.orientation='landscape' if n>7 else 'portrait';ws.page_setup.paperSize=ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0;ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.print_area=f'A1:{last}{max(end,cursor-1)}';ws.oddFooter.right.text='Page &P / &N';ws.oddFooter.left.text=soc['nom'].replace('&','&&')[:100]
    wb.properties.creator=soc['nom'];wb.properties.title=spec['titre'];wb.properties.subject=spec['sous_titre']
    output=io.BytesIO();wb.save(output);return output.getvalue()


class EditionViewSet(MetierViewSet):
    """Ressource Edition ; contrats HTTP et validations métier conservés."""

    @action(detail=False, methods=['get'])
    def societe(self, request):
        sid=ident(_societe_param(request));assert_acces_societe(request.user,sid)
        return Response(identite(Societe.objects.get(id=sid)))


    @action(detail=False, methods=['post'])
    def telecharger(self, request):
        sid=ident(_societe_param(request));assert_acces_societe(request.user,sid)
        if len(request.body)>4000000: raise ValidationError('Document trop volumineux.')
        spec=normaliser(request.data);soc=identite(Societe.objects.get(id=sid));fmt=request.data.get('format')
        if fmt not in ['pdf','xlsx']: raise ValidationError('Format non pris en charge.')
        data=pdf(spec,soc) if fmt=='pdf' else xlsx(spec,soc)
        r=HttpResponse(data,content_type='application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        nom=re.sub(r'[^\w .-]','',spec['titre'])[:100].strip() or 'Document'
        r['Content-Disposition']=content_disposition_header(True,f'{nom}.{fmt}');r['Cache-Control']='private, no-store'
        r['X-Content-Type-Options']='nosniff';return r


# Anciens points d’entrée conservés pour les intégrations existantes.
societe = EditionViewSet.as_view({'get': 'societe'}, http_method_names=['get', 'options'], detail=False, basename='edition')
telecharger = EditionViewSet.as_view({'post': 'telecharger'}, http_method_names=['post', 'options'], detail=False, basename='edition')
